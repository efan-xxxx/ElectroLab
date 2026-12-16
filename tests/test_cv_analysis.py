from dataclasses import replace
from pathlib import Path
import numpy as np
import pytest

from electrolab.cv_data import CVCycle
from electrolab.model import Source,DataError
from electrolab.cv_analysis import (PeakSpec, extract_peak, average_cycles, linear_fit,
                                    b_value,diffusion,tafel,stability,track_peaks)


def synthetic(speed=.001,number=1):
    e=np.r_[np.linspace(-1,1,201),np.linspace(1,-1,201)[1:]]
    current=np.r_[np.exp(-((e[:201]-.3)/.12)**2),
                  -np.exp(-((e[201:]+.3)/.12)**2)]*speed**.7
    return CVCycle(str(number)+str(speed),"A",speed,number,tuple(e),tuple(current),
                   Source(Path("synthetic"),"fixture","synthetic","",False,"synthetic"),
                   tuple(range(1,len(e)+1)),"A",True,"synthetic")


def test_peaks_matching_and_b():
    peaks=[extract_peak(synthetic(speed),PeakSpec("Ox",1,.1,.5)) for speed in (.001,.002,.004,.008)]
    assert all(p["ep"]==pytest.approx(.3) for p in peaks)
    fit=b_value(peaks)
    assert fit["b"]==pytest.approx(.7) and fit["r2"]==pytest.approx(1)
    reductions=[extract_peak(synthetic(speed),PeakSpec("Red",-1,-.5,-.1,-1)) for speed in (.001,.002,.004)]
    assert b_value(reductions)["b"]==pytest.approx(.7)
    assert all(p["ip"]<0 and p["ep"]==pytest.approx(-.3) for p in reductions)
    c=synthetic()
    manual=extract_peak(c,PeakSpec("Ox",1,.1,.5),129)
    assert manual["manual"] and manual["index"]==129


def test_interpolated_average_and_stability():
    a,b=synthetic(number=1),synthetic(number=2)
    b=replace(b,potential=b.potential[::2],current=tuple(np.array(b.current)[::2]*2),
              source_rows=b.source_rows[::2])
    mean=average_cycles([a,b],101)
    assert len(mean["potential"])==202 and max(mean["current"])==pytest.approx(1.5*max(a.current),rel=.02)
    result=stability([a,b])
    assert all(r["flagged"] for r in result[0]["branches"])
    assert result[0]["branches"][0]["peak_current_change"]==pytest.approx(1,rel=.02)


def test_tafel_known_slope_and_reproducibility():
    c=synthetic()
    e=np.asarray(c.potential)
    c=replace(c,current=tuple(-10**((e-.2)/.12)))
    a=tafel(c,1,-.1,.25,peak_name="Red",excluded=[100],reason="synthetic exclusion")
    b=tafel(c,1,-.1,.25,peak_name="Red",excluded=[100],reason="synthetic exclusion")
    assert a==b and a["apparent_tafel_mV_dec"]==pytest.approx(120)
    assert 100 not in a["selected_indexes"] and a["r2"]==pytest.approx(1)


def test_diffusion_units_and_known_result():
    peaks=[]
    d=2e-8
    for speed in (.0001,.0002,.0004,.0008):
        p=extract_peak(synthetic(speed),PeakSpec("Ox",1,.1,.5))
        p["ip"]=2.69e5 * 2**1.5 * .7 * 1e-6 * np.sqrt(d*speed)
        peaks.append(p)
    result=diffusion(peaks,n=2,area=.7e-4,concentration=.001,temperature=298.15,
                     area_unit="m2",concentration_unit="mol/L",model_confirmed=True)
    assert result["apparent_D_cm2_s"]==pytest.approx(d)
    for p in peaks:
        p["ip"]/=.7
        p["current_unit"]="A/cm2"
    assert diffusion(peaks,n=2,area=.7,concentration=1e-6,temperature=298.15,
                     model_confirmed=True)["apparent_D_cm2_s"]==pytest.approx(d)
    for p in peaks:p["current_unit"]="A/g"
    with pytest.raises(DataError,match="质量"):
        diffusion(peaks,n=2,area=.7,concentration=1e-6,temperature=298.15,model_confirmed=True)


def test_fit_errors():
    with pytest.raises(DataError):linear_fit([1,1,1],[1,2,3])
    with pytest.raises(DataError):linear_fit([1,2,3],[1,float("nan"),3])
    p=extract_peak(synthetic(),PeakSpec("Ox",1,.1,.5))
    with pytest.raises(DataError):b_value([p,p,p])
    p["ip"]=0
    with pytest.raises(DataError):b_value([p])
    with pytest.raises(DataError):diffusion([p],n=1,area=1,concentration=1,temperature=298)


def test_peak_tracking_avoids_stronger_neighbor():
    a=synthetic(.001)
    b=synthetic(.002)
    e=np.asarray(b.potential)
    current=np.asarray(b.current)+2*max(b.current)*np.exp(-((e-.7)/.06)**2)
    b=replace(b,current=tuple(current))
    peaks=track_peaks([a,b],PeakSpec("Ox",1,.1,.9),.15)
    assert peaks[1]["ep"]==pytest.approx(.3)
    assert not peaks[1]["manual"] and peaks[1]["tracked_from"]==a.id
