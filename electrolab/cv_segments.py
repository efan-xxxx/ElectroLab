"""Detection-only segmentation; measured potential/current are never smoothed or replaced."""
from dataclasses import dataclass
import numpy as np
from scipy.ndimage import median_filter
from .model import DataError


@dataclass(frozen=True)
class Segment:
    start_index: int
    end_index: int
    direction: int
    start_potential: float
    end_potential: float
    complete: bool = False
    label: str = ""

    def __post_init__(self):
        for name in ("start_index","end_index","direction"):
            object.__setattr__(self,name,int(getattr(self,name)))
        object.__setattr__(self,"complete",bool(self.complete))


def detect_segments(potential, *, threshold=1e-8, min_points=3, min_span=None,
                    min_distance=3, smooth_window=1):
    raw=np.asarray(potential,dtype=float)
    if len(raw)<3 or not np.isfinite(raw).all():
        raise DataError("扫描段至少需要三个有限点且电位范围非零。")
    span=float(np.ptp(raw))
    if span==0:
        return [Segment(0,len(raw)-1,0,float(raw[0]),float(raw[-1]))]
    amplitude=max(span*.005,threshold*2) if min_span is None else min_span
    if (not np.isfinite([threshold,amplitude]).all() or threshold<0 or amplitude<=0
            or min_points<2 or min_distance<1 or smooth_window<1 or smooth_window%2!=1):
        raise DataError("分段阈值/跨度须有效，段长度至少 2，平滑窗口须为正奇数。")
    e=median_filter(raw,size=smooth_window,mode="nearest") if smooth_window>1 else raw
    # Direction is confirmed by accumulated motion, not by the sign of a single noisy difference.
    cuts=[0]; direction=0; extreme=0
    for i in range(1,len(e)):
        if direction==0:
            if abs(e[i]-e[0])>max(threshold,amplitude) and i+1>=min_points:
                direction=1 if e[i]>e[0] else -1
                extreme=int(np.argmax(e[:i+1]) if direction==1 else np.argmin(e[:i+1]))
        elif direction*(e[i]-e[extreme])>=0:
            extreme=i
        elif (direction*(e[extreme]-e[i])>=max(amplitude,threshold)
              and extreme-cuts[-1]+1>=min_points and extreme-cuts[-1]>=min_distance
              and i-extreme>=min_distance and i-extreme+1>=min_points):
            cuts.append(extreme)
            direction=-direction
            extreme=i
    cuts.append(len(raw)-1)
    result=[]
    for a,b in zip(cuts[:-1],cuts[1:]):
        delta=e[b]-e[a]
        sign=1 if delta>threshold else -1 if delta < -threshold else 0
        result.append(Segment(a,b,sign,float(raw[a]),float(raw[b])))
    return result


def group_segments(potential, segments, *, tolerance=None, phase=0):
    """Return (first,last,type,position) with shared measured turning points.

    Phase 0 starts at the first complete window traversal; +/-1 explicitly selects
    the first branch of a cycle. A direction sequence alone cannot establish phase.
    """
    e=np.asarray(potential); span=float(np.ptp(e))
    if span==0:return [(0,len(e)-1,"partial_segment","interior")]
    tol=max(span*.02,1e-9) if tolerance is None else tolerance
    if not np.isfinite(tol) or tol<=0 or tol>=span/2 or phase not in (-1,0,1):
        raise DataError("闭合容差须在零和半个电位窗口之间，配对方向须为自动/+1/-1。")
    if (phase==0 and len(segments)==3 and segments[0].direction==segments[-1].direction
            and abs(e[-1]-e[0])<=tol
            and abs(segments[1].end_potential-segments[1].start_potential)>=span-tol):
        # A complete OCP-start loop consists of partial + full-window + partial branches.
        return [(0,len(e)-1,"full_cycle","")]
    result=[]; k=0
    while k<len(segments):
        s=segments[k]
        full_span=abs(s.end_potential-s.start_potential)>=span-tol
        first_partial=(k==0 and len(segments)>1 and
                       (not full_span or (phase and s.direction!=phase)))
        if not first_partial and k+1<len(segments):
            t=segments[k+1]
            if (s.direction and s.direction==-t.direction and full_span
                and abs(t.end_potential-s.start_potential)<=tol):
                result.append((s.start_index,t.end_index,"full_cycle",""));k+=2;continue
        kind="half_cycle" if s.direction and len(segments)>1 and (k==0 or k==len(segments)-1) else "partial_segment"
        position="leading" if k==0 and len(segments)>1 else "trailing" if k==len(segments)-1 else "interior"
        # Short edge scans are incomplete partial segments, not claimed full half-window traversals.
        result.append((s.start_index,s.end_index,kind,position));k+=1
    return result
