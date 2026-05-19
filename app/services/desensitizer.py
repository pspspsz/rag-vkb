"""机制3：脱敏管道

两段式推理:
  Stage 1: 高权限检索 → 结构化 JSON {conclusion, summary, numbers, full_context}
  Stage 2: 按角色最大粒度裁剪字段 → 禁词过滤 → 低权限输出
"""
import re
import json
from typing import List, Dict, Tuple
from app.core.config_loader import ConfigLoader


class Desensitizer:

    def __init__(self):
        self.cfg = ConfigLoader()

    # ---- 粒度层级定义 ----
    # L0 = 无权限, L1 = 仅结论, L2 = 摘要(无数字), L3 = 含数值, L4 = 完整

    FIELD_MAP = {
        "conclusion": 1,    # L1 可见
        "summary": 2,       # L2 可见
        "numbers": 3,       # L3 可见
        "full_context": 4   # L4 可见
    }

    def process(self, raw_text: str, user_role: str,
                knowledge_types: List[str]) -> dict:
        """
        对原始文本执行脱敏管道。
        返回: {output_text, output_level, stripped_fields, censored_words, retry_count, blocked}
        """
        max_level = self._get_max_level(user_role, knowledge_types)

        # Stage 1: 结构化提取
        structured = self._stage1_extract(raw_text)

        # Stage 2: 按角色裁剪
        stripped_fields = []
        output_parts = []

        for field, min_level in self.FIELD_MAP.items():
            if min_level <= max_level:
                output_parts.append(structured.get(field, ""))
            else:
                stripped_fields.append(field)

        output_text = "\n".join(p for p in output_parts if p)

        # Stage 3: 禁词过滤
        cen_result = self._censor(output_text, user_role, max_level)

        if cen_result["blocked"]:
            return {
                "output_text": "内容包含敏感信息，已拦截",
                "output_level": max_level,
                "stripped_fields": stripped_fields,
                "censored_words": cen_result["matched"],
                "retry_count": cen_result.get("retries", 0),
                "blocked": True
            }

        return {
            "output_text": cen_result["text"],
            "output_level": max_level,
            "stripped_fields": stripped_fields,
            "censored_words": cen_result["matched"],
            "retry_count": cen_result.get("retries", 0),
            "blocked": False
        }

    def _stage1_extract(self, raw_text: str) -> dict:
        """Stage 1: 从原始文本中提取结构化字段。
        实际生产环境应使用 LLM 做精确提取。这里使用规则-based 方法模拟。
        """
        # 尝试解析 JSON
        try:
            parsed = json.loads(raw_text)
            return {
                "conclusion": parsed.get("conclusion", parsed.get("结论", "")),
                "summary": parsed.get("summary", parsed.get("摘要", "")),
                "numbers": parsed.get("numbers", parsed.get("数值", "")),
                "full_context": parsed.get("full_context", parsed.get("完整内容", raw_text))
            }
        except (json.JSONDecodeError, TypeError):
            pass

        # 规则提取：按段落和数字特征拆分
        lines = raw_text.strip().split("\n")
        conclusion = lines[0] if lines else raw_text[:200]

        # 提取含数字的行作为 numbers
        number_lines = [l for l in lines if re.search(r'\d', l)]

        # 摘要：去除含数字行的其余文本
        summary_lines = [l for l in lines if not re.search(r'\d\.?\d*%?', l)][:3]

        return {
            "conclusion": conclusion,
            "summary": " ".join(summary_lines) if summary_lines else raw_text[:300],
            "numbers": " | ".join(number_lines) if number_lines else "",
            "full_context": raw_text
        }

    def _censor(self, text: str, user_role: str, max_level: int,
                max_retries: int = 3) -> dict:
        """禁词过滤：扫描文本中的敏感词。L4 不裁剪，L3 仅标记，L0-L2 移除敏感句。"""
        forbidden = self.cfg.get_forbidden_words()
        matched = []

        for word in forbidden:
            if word in text:
                matched.append(word)

        if not matched:
            return {"text": text, "matched": [], "blocked": False, "retries": 0}

        # L4: 完整权限，不做任何裁剪
        if max_level >= 4:
            return {"text": text, "matched": matched, "blocked": False, "retries": 0}

        # L3: 保留内容但加脱敏标记
        if max_level == 3:
            return {
                "text": text + "\n[注意：以上内容含敏感信息，已做标记]",
                "matched": matched, "blocked": False, "retries": 0
            }

        # L0-L2: 移除含禁词的句子
        retries = 0
        current_text = text
        while retries < max_retries:
            current_matched = [w for w in forbidden if w in current_text]
            if not current_matched:
                break

            # 移除含第一个禁词的句子
            bad_word = current_matched[0]
            sentences = re.split(r'[。！？\n]', current_text)
            filtered = [s for s in sentences if bad_word not in s]
            current_text = "。".join(filtered)
            retries += 1

        # 再次检查
        final_matched = [w for w in forbidden if w in current_text]
        if final_matched:
            # L3-L4 角色允许看到部分敏感信息但做标记
            if max_level >= 3:
                return {
                    "text": current_text + "\n[注意：以上内容经脱敏处理]",
                    "matched": matched,
                    "blocked": False,
                    "retries": retries
                }
            return {"text": current_text, "matched": matched, "blocked": True, "retries": retries}

        return {"text": current_text, "matched": matched, "blocked": False, "retries": retries}

    def _get_max_level(self, user_role: str, knowledge_types: List[str]) -> int:
        """获取角色在多个知识类型中的最大允许输出粒度 (取最严格的限制)"""
        levels = []
        for kt in knowledge_types:
            levels.append(self.cfg.get_role_max_level(user_role, kt))
        if not levels:
            return 0
        return max(levels)  # 取最高，因为用户问的是多类知识
