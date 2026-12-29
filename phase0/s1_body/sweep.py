import sys,pathlib; sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from vfp.anny_adapter import AnnyAdapter; from vfp import measure as M
ad=AnnyAdapter()
for k in ["height","weight","muscle","proportions","gender","age"]:
    row=[]
    for val in (0.0,0.5,1.0):
        m=M.measure(ad.generate({k:val}),ad.faces); row.append(tuple(round(m[n]["value"],3) for n in ["stature","chest_circumference","waist_circumference","hip_circumference"]))
    print(k,row)
m=M.measure(ad.generate({}),ad.faces); print(m["chest_circumference"])
