"""CV calculations with explicit selections and serializable provenance."""
from dataclasses import asdict, dataclass
import math

import numpy as np
from scipy import stats
from scipy.signal import find_peaks

from .cv_data import CVCycle, direction_indices, object_metadata
from .model import DataError


@dataclass(frozen=True)
class PeakSpec:
    name: str
    direction: int
    low: float
    high: float
    polarity: int = 1
    baseline: bool = False

    def __post_init__(self):
        if (not self.name.strip() or self.direction not in (-1,1) or self.polarity not in (-1,1)
                or not np.isfinite([self.low,self.high]).all() or self.low >= self.high):
            raise DataError("峰名称、扫描方向、极性及电位窗口无效。")


def branch(cycle, direction):
    if direction not in (-1,1):
        raise DataError("扫描方向须为 +1 或 -1。")
    if cycle.direction_override in (-1,1):
        indexes=[np.arange(len(cycle.potential))] if cycle.direction_override==direction else []
    elif cycle.segments:
        indexes=[np.arange(s.start_index,s.end_index+1) for s in cycle.segments if s.direction==direction]
    else:
        indexes = [idx for sign,idx in direction_indices(cycle.potential) if sign == direction]
    if not indexes:
        raise DataError("该圈缺少所选扫描方向。")
    return np.unique(np.concatenate(indexes))


def linear_fit(x,y):
    x,y = np.asarray(x,dtype=float),np.asarray(y,dtype=float)
    if len(x)!=len(y) or len(x)<3 or not np.isfinite([x,y]).all() or np.ptp(x)==0 or np.ptp(y)==0:
        raise DataError("线性拟合需要至少三个有限点，且横纵轴均有变化。")
    fit = stats.linregress(x,y)
    confidence = float(stats.t.ppf(.975,len(x)-2) * fit.stderr)
    intercept_confidence=float(stats.t.ppf(.975,len(x)-2)*fit.intercept_stderr)
    return dict(slope=float(fit.slope), intercept=float(fit.intercept), r2=float(fit.rvalue**2),
                stderr=float(fit.stderr), intercept_stderr=float(fit.intercept_stderr),
                slope_ci95=[float(fit.slope-confidence),float(fit.slope+confidence)], n=len(x),
                intercept_ci95=[float(fit.intercept-intercept_confidence),float(fit.intercept+intercept_confidence)],
                x=x.tolist(),y=y.tolist(),fitted=(fit.intercept+fit.slope*x).tolist())


def average_cycles(cycles, points=401):
    cycles = list(cycles)
    if len(cycles)<2 or points<3:
        raise DataError("平均至少需要两圈和三个网格点。")
    keys = {(c.sample,c.rate,c.current_unit) for c in cycles}
    if len(keys)!=1:
        raise DataError("仅可平均同一样品、扫速及电流单位的圈数。")
    output_e,output_i = [],[]
    for direction in (1,-1):
        curves=[]
        for c in cycles:
            idx=branch(c,direction)
            e=np.asarray(c.potential)[idx]
            i=np.asarray(c.current)[idx]
            grid, inverse = np.unique(e,return_inverse=True)
            # Repeated potentials within one branch are explicitly averaged.
            values=np.bincount(inverse,weights=i)/np.bincount(inverse)
            curves.append((grid,values))
        lo=max(e.min() for e,_ in curves)
        hi=min(e.max() for e,_ in curves)
        if lo>=hi:
            raise DataError("所选圈没有共同电位范围。")
        grid=np.linspace(lo,hi,points)
        values=np.mean([np.interp(grid,e,i) for e,i in curves],axis=0)
        if direction<0:
            grid,values=grid[::-1],values[::-1]
        output_e.extend(grid.tolist())
        output_i.extend(values.tolist())
    return dict(potential=output_e,current=output_i,cycles=[c.id for c in cycles],points_per_branch=points,
                current_unit=cycles[0].current_unit,sample=cycles[0].sample,rate=cycles[0].rate,
                method="branchwise-linear-interpolation; repeated-E mean; common-range only")


def extract_peak(cycle,spec,manual_index=None):
    idx=branch(cycle,spec.direction)
    e=np.asarray(cycle.potential)
    current=np.asarray(cycle.current)
    idx=idx[(e[idx]>=spec.low)&(e[idx]<=spec.high)]
    if len(idx)<3:
        raise DataError("峰窗口在所选扫描支路内少于三个点。")
    baseline=np.zeros(len(idx))
    if spec.baseline:
        first,last=int(np.argmin(e[idx])),int(np.argmax(e[idx]))
        if e[idx][first]==e[idx][last]:
            raise DataError("局部基线需要不同电位端点。")
        baseline=np.interp(e[idx],e[idx][[first,last]],current[idx][[first,last]])
    corrected=current[idx]-baseline
    candidates,_=find_peaks(spec.polarity*corrected)
    endpoint=False
    if manual_index is None:
        if len(candidates):
            local=int(candidates[np.argmax(spec.polarity*corrected[candidates])])
        else:
            local=int(np.argmax(spec.polarity*corrected))
            endpoint=local in (0,len(idx)-1)
    else:
        positions=np.flatnonzero(idx==manual_index)
        if not len(positions):
            raise DataError("手选点不在所选支路或窗口内。")
        local=int(positions[0])
    index=int(idx[local])
    return dict(cycle_id=cycle.id,sample=cycle.sample,rate=cycle.rate,cycle=cycle.number,
                **{k:v for k,v in object_metadata(cycle).items() if k not in ("sample","rate","direction")},
                peak=spec.name,ep=float(e[index]),ip=float(corrected[local]),raw_ip=float(current[index]),
                baseline=float(baseline[local]),current_unit=cycle.current_unit,index=index,
                source_row=cycle.source_rows[index],spec=asdict(spec),
                candidate_indexes=[int(idx[v]) for v in candidates],
                manual=manual_index is not None,endpoint_warning=endpoint)


def track_peaks(cycles,spec,max_shift):
    if not np.isfinite(max_shift) or max_shift<=0:
        raise DataError("最大追踪峰位偏移须为正值。")
    previous={}
    output=[]
    for cycle in sorted(cycles,key=lambda c:(c.sample,c.rate,c.number)):
        peak=extract_peak(cycle,spec)
        prior=previous.get(cycle.sample)
        if prior is not None:
            candidates=peak["candidate_indexes"]
            if not candidates:
                raise DataError(f"{cycle.sample} 在 {cycle.rate:g} V/s 窗口内未发现可追踪内部峰，请手动选峰。")
            index=min(candidates,key=lambda i:abs(cycle.potential[i]-prior["ep"]))
            if abs(cycle.potential[index]-prior["ep"])>max_shift:
                raise DataError("对应峰位移超过用户设定上限，请调整窗口或手动确认。")
            peak=extract_peak(cycle,spec,index)
            peak["manual"]=False
            peak["tracked_from"]=prior["cycle_id"]
        peak["tracking_max_shift_V"]=max_shift
        previous[cycle.sample]=peak
        output.append(peak)
    return output


def b_value(peaks):
    rates,currents = _kinetic_points(peaks)
    fit=linear_fit(np.log10(rates),np.log10(np.abs(currents)))
    return dict(**fit,b=fit["slope"],log10_a=fit["intercept"],
                x_label="log10 v (V/s)",y_label=f"log10 |Ip| ({peaks[0]['current_unit']})",
                formula="log10(abs(Ip)) = log10(a) + b*log10(v)",rate_unit="V/s",peaks=peaks)


def _kinetic_points(peaks):
    if len({(p["sample"],p["peak"],p["current_unit"]) for p in peaks})!=1:
        raise DataError("请逐样品、逐命名峰并使用相同电流单位拟合。")
    if len({(p["spec"]["direction"],p["spec"]["polarity"]) for p in peaks})!=1:
        raise DataError("同一命名峰的扫描方向及峰极性必须一致。")
    rates=np.array([p["rate"] for p in peaks],dtype=float)
    currents=np.array([p["ip"] for p in peaks],dtype=float)
    if (not len(rates) or not np.isfinite([rates,currents]).all() or np.any(rates<=0)
            or np.any(currents==0) or len(set(rates))!=len(rates)):
        raise DataError("请选择每扫速一个峰，扫速须正值，峰电流须非零且有限。")
    return rates,currents


def diffusion(peaks, *, n, area, concentration, temperature, area_unit="cm2",
              concentration_unit="mol/cm3", model_confirmed=False, mass_g=None):
    if not model_confirmed:
        raise DataError("请确认平面电极、可逆反应、半无限扩散及温度适用条件。")
    if not np.isfinite([n,area,concentration,temperature]).all() or min(n,area,concentration,temperature)<=0:
        raise DataError("n、面积、浓度和温度必须明确填写为正值。")
    if area_unit not in ("cm2","m2") or concentration_unit not in ("mol/cm3","mol/L","mol/m3"):
        raise DataError("面积或浓度单位无效。")
    area_cm2=area*(1e4 if area_unit=="m2" else 1)
    c_cm3=concentration*{"mol/cm3":1,"mol/L":1e-3,"mol/m3":1e-6}[concentration_unit]
    rates,current = _kinetic_points(peaks)
    unit=peaks[0]["current_unit"]
    if unit=="A/cm2":
        current=current*area_cm2
    elif unit=="A/g":
        if mass_g is None or not np.isfinite(mass_g) or mass_g<=0:
            raise DataError("质量归一化电流须提供正值活性物质质量（g）。")
        current=current*mass_g
    elif unit!="A":
        raise DataError("峰电流单位未转换至受支持的安培单位。")
    fit=linear_fit(np.sqrt(rates),np.abs(current))
    if fit["slope"]<=0:
        raise DataError("峰电流对扫速平方根的斜率须为正值。")
    coefficient=2.69e5*math.sqrt(298.15/temperature)
    d=(fit["slope"]/(coefficient*n**1.5*area_cm2*c_cm3))**2
    return dict(**fit,apparent_D_cm2_s=float(d),electron_number=n,area_cm2=area_cm2,
                x_label="sqrt(v) (V/s)^0.5",y_label="|Ip| (A)",
                concentration_mol_cm3=c_cm3,temperature_K=temperature,mass_g=mass_g,
                model="apparent Randles–Sevcik; reversible planar semi-infinite diffusion",
                formula="abs(Ip)=2.69e5*sqrt(298.15/T)*n^1.5*A*C*sqrt(D)*sqrt(v)",
                input_area=area,input_area_unit=area_unit,input_concentration=concentration,
                input_concentration_unit=concentration_unit,peaks=peaks)


def tafel(cycle, direction, low, high, *, peak_name, excluded=(), reason="", baseline=0.):
    if not peak_name.strip() or not np.isfinite([low,high,baseline]).all() or low>=high:
        raise DataError("请输入峰名和有效的电位区间、基线电流。")
    if excluded and not reason.strip():
        raise DataError("排除拟合点需要填写原因。")
    e=np.asarray(cycle.potential); current=np.asarray(cycle.current)-baseline
    idx=branch(cycle,direction)
    idx=idx[(e[idx]>=low)&(e[idx]<=high)]
    idx=np.array([i for i in idx if i not in set(excluded)],dtype=int)
    if len(idx)<3 or np.any(current[idx]==0):
        raise DataError("区间至少需要三个非零电流点。")
    if np.any(current[idx]>0) and np.any(current[idx]<0):
        raise DataError("拟合区间跨越电流零点，请缩小区间。")
    fit=linear_fit(np.log10(np.abs(current[idx])),e[idx])
    return dict(**fit,apparent_tafel_mV_dec=1000*fit["slope"],
                **{k:v for k,v in object_metadata(cycle).items() if k not in ("sample","rate","direction")},
                x_label=f"log10 |I| ({cycle.current_unit})",y_label="Potential (V)",
                tafel_ci95_mV_dec=[1000*v for v in fit["slope_ci95"]],
                cycle_id=cycle.id,sample=cycle.sample,cycle=cycle.number,rate=cycle.rate,
                peak=peak_name,direction=direction,potential_range=[low,high],
                selected_indexes=idx.tolist(),excluded_indexes=list(excluded),exclude_reason=reason,
                baseline_current=baseline,current_unit=cycle.current_unit,potential_unit="V",
                formula="E = intercept + slope*log10(abs(I - baseline)); apparent CV Tafel slope",
                current=current[idx].tolist())


def stability(cycles, *, relative_threshold=.1, potential_threshold=.02):
    if not np.isfinite([relative_threshold,potential_threshold]).all() or min(relative_threshold,potential_threshold)<0:
        raise DataError("稳定性标记阈值须为有限的非负数。")
    ordered=list(cycles)
    if len({(c.sample,c.rate,c.current_unit) for c in ordered})!=1:
        raise DataError("稳定性比较应选择同一样品、同一扫速和单位。")
    results=[]
    for previous,current in zip(ordered,ordered[1:]):
        changes=[]
        for direction,polarity in ((1,1),(-1,-1)):
            lo=max(min(previous.potential),min(current.potential))
            hi=min(max(previous.potential),max(current.potential))
            spec=PeakSpec("stability",direction,lo,hi,polarity)
            a,b=extract_peak(previous,spec),extract_peak(current,spec)
            relative=(abs(b["ip"])-abs(a["ip"]))/abs(a["ip"]) if a["ip"] else None
            shift=b["ep"]-a["ep"]
            ea=np.asarray(previous.potential)[branch(previous,direction)]
            ia=np.asarray(previous.current)[branch(previous,direction)]
            eb=np.asarray(current.potential)[branch(current,direction)]
            ib=np.asarray(current.current)[branch(current,direction)]
            grid=np.linspace(lo,hi,201)
            aa,bb=np.argsort(ea),np.argsort(eb)
            rms=float(np.sqrt(np.mean((np.interp(grid,ea[aa],ia[aa])-np.interp(grid,eb[bb],ib[bb]))**2)))
            changes.append(dict(direction=direction,peak_current_change=relative,peak_shift_V=shift,rms=rms,
                                flagged=relative is None or abs(relative)>relative_threshold or abs(shift)>potential_threshold))
        results.append(dict(previous=previous.id,current=current.id,branches=changes))
    return results
