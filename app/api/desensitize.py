"""脱敏 API"""
from fastapi import APIRouter
from app.models.search import DesensitizeRequest, DesensitizeResult
from app.services.desensitizer import Desensitizer
from app.core.config_loader import ConfigLoader

router = APIRouter(tags=["desensitize"])
cfg = ConfigLoader()


@router.post("/desensitize", response_model=DesensitizeResult)
def desensitize(req: DesensitizeRequest):
    """对文本执行脱敏处理，返回按角色裁剪后的输出"""
    d = Desensitizer()
    result = d.process(
        raw_text=req.raw_text,
        user_role=req.user_role,
        knowledge_types=req.knowledge_types
    )
    return DesensitizeResult(**result)


@router.get("/desensitize/roles")
def list_roles():
    """列出所有角色及其权限配置"""
    roles = cfg.permissions.get("roles", {})
    return {"roles": {k: v for k, v in roles.items()}}


@router.get("/desensitize/forbidden-words")
def get_forbidden_words():
    """列出所有禁词"""
    return {"forbidden_words": cfg.permissions.get("forbidden_words", [])}


@router.get("/desensitize/levels")
def get_levels():
    """列出粒度层级定义"""
    return {
        "levels": {
            "L0": "无权限 — 不知道有这项知识的存在",
            "L1": "结论 — 只知道判断结果，不知道依据",
            "L2": "摘要 — 知道大致原因，不含数字",
            "L3": "数值 — 知道具体数值",
            "L4": "完整 — 可看完整知识条目"
        }
    }
