from datetime import datetime
import pandas as pd
from src.routing.journeys import JourneyPlanner
from src.config import load_config

def test_two_bus_journey_has_ordered_legs_and_buffer():
    p=JourneyPlanner.__new__(JourneyPlanner)
    p.cfg=load_config();p.cfg["journey"]["walk_max_m"]=100
    p.schedule=None;p.speed={};p.city={};p.crowd=None
    p.stops=pd.DataFrame({"stop_id":["a","x","b"],"stop_name":["A","X","B"],"stop_lat":[28.6,28.63,28.66],"stop_lon":[77.2]*3})
    rows=[]
    for route,indices in [("R1",[0,1]),("R2",[1,2])]:
        for seq,index in enumerate(indices):
            row=p.stops.iloc[index].to_dict();row.update(route_id=route,route_short=route,direction_id=0,seq=seq,dist_m=seq*3300)
            rows.append(row)
    p.rs=pd.DataFrame(rows)
    result=p.plan_with_transfer((28.6,77.2),(28.66,77.2),datetime(2026,11,20,8))
    assert len(result)==1
    journey=result[0]
    assert journey["transfers"]==1
    assert [leg["route"] for leg in journey["legs"]]==["R1","R2"]
    assert journey["transfer_stop"]=="X"
    assert journey["total_min"]==round(sum(leg["total_min"] for leg in journey["legs"])+2,1)
    assert p.plan_with_transfer((28.66,77.2),(28.6,77.2),datetime(2026,11,20,8))==[]
    assert p.plan_with_transfer((28.6,77.2),(28.66,77.2),datetime(2026,11,20,8),max_transfers=0)==[]


def test_nearby_boarding_alternative_is_checked_after_closest_has_no_service():
    p=JourneyPlanner.__new__(JourneyPlanner)
    p.cfg=load_config();p.speed={};p.city={};p.crowd=None
    p.stops=pd.DataFrame({"stop_id":["a","a2","b"],"stop_name":["A","A2","B"],
                          "stop_lat":[28.6,28.601,28.66],"stop_lon":[77.2]*3})
    p.rs=p.stops.assign(route_id="R",route_short="R",direction_id=0,seq=[0,1,2],dist_m=[0.,100.,6600.])
    class Timetable:
        def next_trip(self, route, board, alight, depart, walk, **kwargs):
            if board == "a":
                return None
            assert kwargs["direction"] == 0 and kwargs["prefer_arrival"] is True
            return dict(wait=5,ride=10,departure=depart.isoformat())
    p.schedule=Timetable()
    options=p.plan((28.6,77.2),(28.66,77.2),datetime(2026,11,20,8))
    assert len(options)==1
    assert options[0]["board"]["name"]=="A2"


def test_later_interchange_is_checked_when_first_connection_has_no_service():
    p=JourneyPlanner.__new__(JourneyPlanner)
    p.cfg=load_config();p.cfg["journey"]["walk_max_m"]=100
    p.speed={};p.city={};p.crowd=None
    p.stops=pd.DataFrame({"stop_id":["a","x","y","b"],"stop_name":["A","X","Y","B"],
        "stop_lat":[28.6,28.62,28.64,28.66],"stop_lon":[77.2]*4})
    rows=[]
    for route,indices in [("R1",[0,1,2]),("R2",[1,2,3])]:
        for seq,index in enumerate(indices):
            row=p.stops.iloc[index].to_dict()
            row.update(route_id=route,route_short=route,direction_id=0,seq=seq,dist_m=seq*2200.)
            rows.append(row)
    p.rs=pd.DataFrame(rows)
    class Timetable:
        def next_trip(self, route, board, alight, depart, walk, **kwargs):
            if route == "R2" and board == "x":
                return None
            return dict(wait=5,ride=10,departure=depart.isoformat())
    p.schedule=Timetable()
    options=p.plan_with_transfer((28.6,77.2),(28.66,77.2),datetime(2026,11,20,8))
    assert len(options)==1
    assert options[0]["transfer_stop"]=="Y"


def test_connection_buffer_uses_unrounded_arrival():
    from datetime import timedelta
    p=JourneyPlanner.__new__(JourneyPlanner)
    p.cfg=load_config();p.cfg["journey"]["walk_max_m"]=100
    p.speed={};p.city={};p.crowd=None
    p.stops=pd.DataFrame({"stop_id":["a","x","b"],"stop_name":["A","X","B"],
                          "stop_lat":[28.6,28.63,28.66],"stop_lon":[77.2]*3})
    p.rs=pd.concat([
        p.stops.iloc[:2].assign(route_id="R1",route_short="R1",direction_id=0,seq=[0,1],dist_m=[0.,3300.]),
        p.stops.iloc[1:].assign(route_id="R2",route_short="R2",direction_id=0,seq=[0,1],dist_m=[0.,3300.])
    ])
    start=datetime(2026,12,2,8)
    onward=[]
    class Timetable:
        def next_trip(self, route, board, alight, depart, walk, **kwargs):
            if route == "R2":
                onward.append(depart)
            ride=10.04 if route == "R1" else 5
            return dict(wait=0,ride=ride,departure=depart.isoformat(),
                        arrival=(depart+timedelta(minutes=ride)).isoformat(),trip_id=route)
    p.schedule=Timetable()
    result=p.plan_with_transfer((28.6,77.2),(28.66,77.2),start)
    assert result and result[0]["legs"][0]["trip_id"] == "R1"
    assert onward == [start+timedelta(minutes=12.04)]


def test_faster_transfer_competes_with_direct_route():
    p=JourneyPlanner.__new__(JourneyPlanner)
    p.cfg=load_config();p.cfg["journey"]["walk_max_m"]=100
    p.schedule=None;p.city={};p.crowd=None
    p.speed={("slow","weekday",8):3,("fast1","weekday",8):60,("fast2","weekday",8):60}
    p.stops=pd.DataFrame({"stop_id":["a","x","b"],"stop_name":["A","X","B"],"stop_lat":[28.6,28.63,28.66],"stop_lon":[77.2]*3})
    rows=[]
    for route,indices in [("slow",[0,2]),("fast1",[0,1]),("fast2",[1,2])]:
        for seq,index in enumerate(indices):
            row=p.stops.iloc[index].to_dict()
            row.update(route_id=route,route_short=route,direction_id=0,seq=seq,dist_m=index*3300.)
            rows.append(row)
    p.rs=pd.DataFrame(rows)
    result=p.plan_with_transfer((28.6,77.2),(28.66,77.2),datetime(2026,11,20,8),n=1)
    assert result[0]["transfers"]==1
    assert result[0]["route"]=="fast1 + fast2"
    assert p.plan_with_transfer((0,0),(28.66,77.2),datetime(2026,11,20,8))==[]
