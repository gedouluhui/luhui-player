"""GLSL 画质增强档位（mpv user-shader 热切换）的单一事实表。

为什么单独成表而不塞进 `tweaks.py`：
`tweaks` 里的项都是「属性 → 单值」，`set_tweak` 会走 `set_property`；而 mpv 的
`glsl-shaders` 是一个**路径列表属性**，改它要用 `change-list glsl-shaders set/clr`，
并且界面显示的必须是「列表解析回档位」，不能拿「我请求过的档位名」冒充当前值。

安全边界：
- 档位 id 只在白名单里取，配置里写任意路径也只会回退 off，绝不会把外部路径递给内核；
- 文件必须真实存在于随包 `packaging/assets/shaders/` 目录内（realpath 前缀校验），
  缺文件时 `apply` 返回失败且**不**改内核，界面照实提示，不做"假开启"。
"""
from __future__ import annotations

import os
from typing import Any

PRESETS: tuple[tuple[str, str], ...] = (
    ("off", "关闭（原生画面）"),
    ("detail", "细节增强·自然（双边引导）"),
    ("crisp", "细节增强·清晰（超分观感）"),
)
DEFAULT = "off"
_FILES = {"off": (), "detail": ("detail.glsl",), "crisp": ("crisp.glsl",)}


def defaults() -> dict[str, Any]:
    return {"shader_preset": DEFAULT}


def label_for(pid: str) -> str:
    for p, text in PRESETS:
        if p == pid:
            return text
    return pid


def valid(pid: Any) -> bool:
    return str(pid) in _FILES


def _shader_root(assets_dir: str | None = None) -> str:
    if assets_dir is None:
        from .. import config as cfgmod
        assets_dir = cfgmod.ASSETS_DIR
    return os.path.realpath(os.path.join(str(assets_dir), "shaders"))


def _norm(p: Any) -> str:
    try:
        return os.path.normcase(os.path.realpath(os.path.abspath(str(p))))
    except (OSError, ValueError):
        return ""


def resolve_files(pid: str, assets_dir: str | None = None) -> list[str]:
    """档位 id → 经过目录约束与存在性校验的绝对路径列表；非法档位或缺文件返回 []。"""
    pid = str(pid or DEFAULT)
    if pid not in _FILES:
        return []
    names = _FILES[pid]
    if not names:
        return []
    root = _shader_root(assets_dir)
    out: list[str] = []
    for name in names:
        cand = os.path.realpath(os.path.join(root, name))
        try:
            inside = os.path.commonpath([root, cand]) == root
        except ValueError:
            inside = False
        if not inside or not os.path.isfile(cand):
            return []
        out.append(cand)
    return out


def startup_args(cfg: Any, assets_dir: str | None = None) -> list[str]:
    pid = str(cfg.get("shader_preset", DEFAULT)) if hasattr(cfg, "get") else DEFAULT
    files = resolve_files(pid, assets_dir)
    if not files:
        return []
    from .player import mpv_path
    return [f"--glsl-shaders={mpv_path(files[0])}"]


def _list_norm(files: Any) -> list[str]:
    if not isinstance(files, (list, tuple)):
        return []
    return [_norm(f) for f in files]


def pid_from_list(files: Any, assets_dir: str | None = None) -> str | None:
    """内核回报的 `glsl-shaders` 列表 → 对应档位 id；外部自定义列表返回 None。"""
    if not isinstance(files, (list, tuple)):
        return None
    got = _list_norm(files)
    if not got:
        return "off"
    for pid in _FILES:
        want = _list_norm(resolve_files(pid, assets_dir))
        if want and got == want:
            return pid
    return None


def apply(player: Any, pid: str, persist: bool = True,
          assets_dir: str | None = None) -> tuple[str, bool]:
    """热切换（或内核未起时记入配置）。返回 (可读结果说明, 是否成功)。"""
    pid = str(pid or "")
    if pid not in _FILES:
        return f"未知画质增强档位：{pid}", False
    label = label_for(pid)
    files = resolve_files(pid, assets_dir)
    if pid != "off" and not files:
        return f"{label}：随包着色器文件缺失，未启用", False
    want_norm = _list_norm(files)

    if not bool(getattr(player, "running", False)):
        if persist and getattr(player, "cfg", None) is not None:
            player.cfg["shader_preset"] = pid
            try:
                player.cfg.save()
            except Exception:
                pass
        return f"{label}（已记入设置，播放后生效）", True

    from .player import mpv_path
    if pid == "off":
        cmd = ["change-list", "glsl-shaders", "clr", ""]
    else:
        # Windows 下 mpv 字符串列表分隔符是分号；本表当前每档只有 1 个文件。
        cmd = ["change-list", "glsl-shaders", "set",
               ";".join(mpv_path(f) for f in files)]
    try:
        player._req(cmd, timeout=3.0)
    except Exception as exc:
        return f"{label}：下发异常 {type(exc).__name__}: {exc}", False

    actual = player.get("glsl-shaders", None)
    ok = isinstance(actual, list) and _list_norm(actual) == want_norm
    if ok:
        if getattr(player, "_props_lock", None) is not None:
            with player._props_lock:
                player._props["glsl-shaders"] = actual
        if persist and getattr(player, "cfg", None) is not None:
            player.cfg["shader_preset"] = pid
            try:
                player.cfg.save()
            except Exception:
                pass
        try:
            player.sig_info.emit({"glsl-shaders": actual})
        except Exception:
            pass
        return f"{label}（已生效）", True
    return f"{label}：内核未确认生效（当前 {actual!r}）", False
