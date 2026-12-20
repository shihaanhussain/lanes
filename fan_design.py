"""Local curve designs and sensor previews. No fan writes."""
import uuid,threading
import lanes,store,gpu

LOCK=threading.RLock()
DEFAULT=[[30,30],[45,40],[60,60],[70,80],[80,100]]

def validate(points):
    if type(points)!=list or len(points)!=5:
        raise ValueError("Choose five points.")
    previous=(0,0)
    for pair in points:
        if type(pair)!=list or len(pair)!=2 or any(type(x)!=int for x in pair):
            raise ValueError("Enter whole numbers.")
        t,p=pair
        if not (previous[0]<t<=100 and previous[1]<=p<=100):
            raise ValueError("Temperatures must rise and fan percentages cannot decrease.")
        previous=pair

def preview(points,temp):
    validate(points)
    if type(temp)!=int or not 1<=temp<=125:
        return None
    if temp<=points[0][0]:
        return points[0][1]
    for (a,x),(b,y) in zip(points,points[1:]):
        if temp<=b:
            return round(x+(temp-a)*(y-x)/(b-a),1)
    return points[-1][1]

def design(mode,action,points=None):
    if mode not in lanes.profiles() or action not in ("load","save","sample","export","reset"):
        raise ValueError("Choose a mode and curve action.")
    with LOCK:
        saved=store.get("fan_designs",{})
        if action=="reset":
            saved.pop(mode,None)
            store.put("fan_designs",saved)
        if action in ("load","reset"):
            points=saved.get(mode,DEFAULT)
        validate(points)
        result=dict(points=points)
        if action=="save":
            saved[mode]=points
            store.put("fan_designs",saved)
        elif action=="sample":
            temp=(gpu.stats() or {}).get("temp")
            pct=preview(points,temp)
            if pct is None:
                raise ValueError("NVIDIA GPU temperature unavailable.")
            result.update(temp=temp,demand=pct)
        elif action=="export":
            folder=lanes.HOME/"Fan curves"
            folder.mkdir(parents=True,exist_ok=True)
            file=folder/("curve-"+uuid.uuid4().hex[:12]+".csv")
            with file.open("x",encoding="ascii",newline="") as f:
                f.write("temperature_c,fan_percent\r\n")
                for t,p in points:
                    f.write(f"{t},{p}\r\n")
            result.update(path=str(file))
        return result
