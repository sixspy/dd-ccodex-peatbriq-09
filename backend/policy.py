"""泥炭压砖结批与热值出证业务规则。"""
from __future__ import annotations


class PolicyError(Exception):
    pass


class ConflictError(Exception):
    """写口争用 / 重复物化冲突（HTTP 409），如同一出砖单双放。"""


# peatbriq-09 · 出砖含水快测联检口径
EXIT_MOIST_MAX_PCT = 26.0   # 出砖放行快测含水上限（%）
EXIT_REQUIRED_CHECKS = 3    # 每个出砖单齐套所需快测回执（样位分项）数


def assert_exit_joint_ready(joint: dict) -> None:
    """放行前齐套闸：只认快测回执事实，缺测/超标一律拒放。"""
    if not joint.get("complete"):
        raise PolicyError(
            f"出砖含水快测未齐套：应 {joint.get('required')} 项，"
            f"实到 {joint.get('received')} 项，缺 {joint.get('missing')} 项；"
            "缺含水快测回执禁止出正式放行章"
        )
    if not joint.get("all_pass"):
        raise PolicyError(
            f"含水快测联检判定「{joint.get('verdict')}」，超差回执不得放行盖章"
        )


CERT_GRADES = ("优燃", "合格", "次品", "拒收")


def assert_pit_cleared(pit: dict) -> None:
    if not pit.get("cleared"):
        raise PolicyError("采掘塘未核清湿吨，禁止挂晾晒单")


def assert_rack_closed(rack: dict) -> None:
    if not rack.get("closed"):
        raise PolicyError("晾晒架次未收杆，禁止接入压砖机次")


def assert_shift_batched(shift: dict) -> None:
    if not shift.get("batched"):
        raise PolicyError("压砖机次未结批，禁止出具正式热值证")


def assert_formal_cert(cert: dict) -> None:
    if cert.get("is_shadow") or cert.get("status") != "正式":
        raise PolicyError("须绑定正式合格热值证方可发运扣垛吨")
    if cert.get("grade") in ("次品", "拒收"):
        raise PolicyError("热值证未达合格档，禁止发运扣垛")


def assert_stack_has_tons(stack: dict, need: float) -> None:
    tons = float(stack.get("remain_tons", 0))
    if tons + 1e-9 < need:
        raise PolicyError("垛余吨不足，无法发运扣减")


def grade_from_mj(mj_per_kg: float, moisture_pct: float) -> str:
    if mj_per_kg >= 19.5 and moisture_pct <= 22.0:
        return "优燃"
    if mj_per_kg >= 17.5 and moisture_pct <= 25.0:
        return "合格"
    if mj_per_kg >= 15.0:
        return "次品"
    return "拒收"


def handbook_blocks() -> list[dict]:
    from backend.domain_ref import HANDBOOK_APPEND

    base = [
        {
            "title": "湿基采掘",
            "body": "采掘塘核清湿吨并盖章后，才允许开晾晒架次。未清塘的湿吨不得写入晾晒含水采集。",
        },
        {
            "title": "晾晒含水",
            "body": "晾晒架次收杆后锁定含水曲线。快测仪未联机时允许手工录入，但须留痕。",
        },
        {
            "title": "机次结批",
            "body": "压砖机次结批戳记后，才允许出正式热值证。影子证仅供试算，不得用于垛入库或发运。",
        },
        {
            "title": "垛码发运",
            "body": "垛入库须绑合格正式热值证。发运扣吨同时减少垛余吨与发运配额，禁止无证扣吨。",
        },
        {
            "title": "争用",
            "body": "同一机次的结批与热值写口互斥。落败工班只记痕迹，不得覆盖正式证。",
        },
        {
            "title": "出砖快测联检（peatbriq-09）",
            "body": "压砖结批出砖先入待检匣；每一出砖单的含水快测回执须齐套且不超放行上限。"
            "放行章与齐套核验、砖垛入账在同一事务写入，缺快测则放行章零写入；"
            "争用键「出砖快测锁」串行双放、一单一章，禁止缺快测仍出正式放行。",
        },
    ]
    return base + list(HANDBOOK_APPEND)


DOMAIN_BLURB = """
泥炭压砖燃料台贯通湿基采掘登记、晾晒含水采集、压砖机次结批、出砖含水快测联检与放行盖章、热值检定出证、垛码入库与发运扣垛吨。
业务强调机次结批与正式热值证的先后不变量，以及 peatbriq-09「缺含水快测不得出正式放行章」的同事务齐套闸与「出砖快测锁」双放硬闸；外置氧弹热量计与含水快测仪保持空桩可联。
""".strip()