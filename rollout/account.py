import json
from rollout.harness import Harness, HarnessError
h=Harness()
def show(name,m,p,**k):
    try: d=h.call(m,p,**k)
    except HarnessError as e: d=str(e)[:300]
    print("##",name,json.dumps(d,default=str).replace(h.account,"<account>")[:2500])
lic=h.call("GET",f"/ng/api/licenses/account",params={})
for mod,l in (lic or {}).get("allModuleLicenses",{}).items():
    for x in l: print("LIC",mod,x.get("edition"),x.get("licenseType"),x.get("status"),{k:v for k,v in x.items() if k.startswith(("number","workloads","service","cache","hosted"))})
show("project","GET","/ng/api/projects")
show("delegates","GET","/ng/api/delegate-setup/listDelegates")
show("connectors","GET","/ng/api/connectors",params={"pageSize":20})
show("services","GET","/ng/api/servicesV2")
show("envs","GET","/ng/api/environmentsV2")
