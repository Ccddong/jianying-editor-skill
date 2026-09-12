import os
import time
from typing import Union, Optional
import pyJianYingDraft as draft
from utils.formatters import safe_tim, tim

def _transition_cls():
    """取得 Transition 类。

    `Transition` 定义在 pyJianYingDraft/video_segment.py 中，但**未**由包的
    `__init__.py` 导出，因此 `draft.Transition` 会抛 AttributeError；新版若导出则优先用顶层。
    """
    cls = getattr(draft, "Transition", None)
    if cls is not None:
        return cls
    from pyJianYingDraft.video_segment import Transition as _Transition

    return _Transition

class VfxOpsMixin:
    """
    JyProject 的特效与转场 Mixin。
    """
    def add_effect_simple(self, effect_name: str, start_time: Union[str, int] = None, duration: Union[str, int] = "3s",
                          track_name: str = "EffectTrack", params=None):
        """按名称添加画面特效（支持中文名同义词与模糊匹配）。

        注意两个历史缺陷（已修复）：
        1. 本库**没有** `EffectMaterial` 类，旧实现直接构造它必然 AttributeError；
        2. `EffectSegment` 未包含在 `ScriptFile.add_segment` 的素材登记分支里，
           手工 add_segment 会得到一个 material_id 无法解析的片段（剪映提示素材丢失）。
           正确做法是走 `ScriptFile.add_effect`，它会把 VideoEffect 登记进
           `materials.video_effects`。
        """
        if start_time is None:
            start_time = self.get_track_duration(track_name)
        self._ensure_track(draft.TrackType.effect, track_name)

        eff_type = self._resolve_enum(draft.VideoSceneEffectType, effect_name)
        if not eff_type:
            return None

        self.script.add_effect(
            eff_type,
            draft.Timerange(safe_tim(start_time), safe_tim(duration)),
            track_name,
            params=params,
        )

        track = self.script.tracks.get(track_name)
        segs = getattr(track, "segments", None)
        return segs[-1] if segs else None

    def add_transition_simple(
        self,
        transition_name: str,
        video_segment: Optional[draft.VideoSegment] = None,
        duration: Union[str, int] = "1s",
        track_name: Optional[str] = None,
    ):
        # 兼容调用：如果未直接给 segment，则尝试从指定轨道获取最后一个视频片段
        if video_segment is None and track_name:
            track = self.script.tracks.get(track_name)
            if not track or not getattr(track, "segments", None):
                return None
            video_segment = track.segments[-1]

        if video_segment is None:
            return None

        trans_type = self._resolve_enum(draft.TransitionType, transition_name)
        if not trans_type:
            return None

        # add_transition 会自动把转场挂到片段的 extra_material_refs 上
        video_segment.add_transition(trans_type, duration=safe_tim(duration))
        trans = video_segment.transition

        # 片段是在 add_segment 之后补充转场的话，素材不会被自动登记，此处补登记
        transitions = getattr(self.script.materials, "transitions", None)
        if transitions is not None and trans is not None and trans not in transitions:
            transitions.append(trans)
        return trans

    def add_filter_simple(
        self,
        filter_name: str,
        start_time: Union[str, int] = None,
        duration: Union[str, int] = "3s",
        intensity: float = 100.0,
        track_name: str = "FilterTrack",
    ):
        """按名称添加滤镜（支持中文名同义词与模糊匹配），intensity 为 0-100。"""
        if start_time is None:
            start_time = self.get_track_duration(track_name)
        self._ensure_track(draft.TrackType.filter, track_name)

        filt_type = self._resolve_enum(draft.FilterType, filter_name)
        if not filt_type:
            return None

        self.script.add_filter(
            filt_type,
            draft.Timerange(safe_tim(start_time), safe_tim(duration)),
            track_name,
            intensity=float(intensity),
        )
        return True

    def add_segment_animation(
        self,
        segment,
        intro: str = None,
        outro: str = None,
        group: str = None,
        duration: Union[str, int] = None,
    ):
        """为已创建的视觉片段添加入场/出场/组合动画。

        必须在 `script.add_segment` **之前**调用，动画素材才会被自动登记到
        materials.animations 中；若片段已在轨道上，本方法会补登记。
        """
        if intro:
            member = self._resolve_enum(draft.IntroType, str(intro))
            if member:
                segment.add_animation(member, duration=duration)
        if outro:
            member = self._resolve_enum(draft.OutroType, str(outro))
            if member:
                segment.add_animation(member, duration=duration)
        if group:
            member = self._resolve_enum(draft.GroupAnimationType, str(group))
            if member:
                segment.add_animation(member, duration=duration)

        anim = getattr(segment, "animations_instance", None)
        animations = getattr(self.script.materials, "animations", None)
        if anim is not None and animations is not None and anim not in animations:
            animations.append(anim)
        return anim

    def set_segment_volume(self, segment, volume: float):
        """设置片段音量（0.0 为静音）。用于屏蔽素材原声。"""
        if segment is None:
            return None
        segment.volume = float(volume)
        return segment

    def add_background_filling_safe(self, segment, fill_type: str = "blur",
                                    blur: float = 0.375, color: str = "#00000000"):
        """给片段加背景填充（模糊/纯色），并补登记填充素材。

        坑：`ScriptFile.add_segment` 只在**片段入轨那一刻**检查 `background_filling`。
        而常见用法是"先 add_segment 上轨，再补背景填充"，此时素材不会被写进
        `materials.canvases`，草稿里会留一个悬空 `extra_material_refs`，
        剪映打开时会提示"素材丢失"。本方法负责补登记，因此**可在入轨后安全调用**。

        竖屏画布放 16:9 素材、横屏画布放 4:3 照片时需要它来避免黑边。
        """
        if segment is None:
            return None
        if getattr(segment, "background_filling", None) is not None:
            return segment                      # 已有填充，幂等返回

        segment.add_background_filling(fill_type, blur=blur, color=color)
        canvases = getattr(self.script.materials, "canvases", None)
        if canvases is not None and segment.background_filling not in canvases:
            canvases.append(segment.background_filling)
        return segment

    def add_web_asset_safe(self, html_path: str, start_time: Union[str, int] = None, duration: Union[str, int] = "5s", 
                           track_name: str = "WebVfxTrack", output_dir: Optional[str] = None):
        from web_recorder import record_web_animation
        
        if start_time is None:
            start_time = self.get_track_duration(track_name)
        if output_dir is None:
            output_dir = os.path.join(self.root, self.name, "temp_assets")
        os.makedirs(output_dir, exist_ok=True)
        
        video_output = os.path.join(output_dir, f"web_vfx_{int(time.time())}.webm")
        if record_web_animation(html_path, video_output, max_duration=safe_tim(duration)/1e6 + 5):
            return self.add_media_safe(video_output, start_time, duration, track_name=track_name)
        return None
