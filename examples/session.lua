-- Handwritten synthetic schema-3 fixture. All names, positions and timings are fictional.
QuestTempoDB = {
 playtest = { schema=3, id="example", run="bell", route="training", synthetic=true, seq=19,
 events = {
  {seq=1, session=1, at=0, route="training", kind="session", synthetic=true},
  {seq=2, session=1, at=0, route="training", kind="enter"},
  {seq=3, session=1, at=0, route="training", kind="state", level=1, xp=0, money=0,
   map=1,x=0.32,y=0.45, weapon=1, active={[2]={}}, completed={}, inventory={}},
  {seq=4, session=1, at=0, route="training", kind="step", step="gather", task="objective", quest=2, action="START"},
  {seq=5, session=1, at=1, route="training", kind="combat", step="gather", encounter=1, unit=1, solo=true, mob=705},
  {seq=6, session=1, at=9, route="training", kind="kill", step="gather", encounter=1, unit=1, solo=true, mob=705,
   eligible={["2.1"]={item=1,before=0,required=8}}},
  {seq=7, session=1, at=9, route="training", kind="peace", step="gather", encounter=1},
  {seq=8, session=1, at=10, route="training", kind="loot", step="gather", kill=6,
   completeWindow=true, items={[1]=1},results={["2.1"]=true}},
  {seq=9, session=1, at=13, route="training", kind="combat", step="gather", encounter=2, unit=2, solo=true, mob=705},
  {seq=10, session=1, at=20, route="training", kind="kill", step="gather", encounter=2, unit=2, solo=true, mob=705,
   eligible={["2.1"]={item=1,before=1,required=8}}},
  {seq=11, session=1, at=20, route="training", kind="peace", step="gather", encounter=2},
  {seq=12, session=1, at=21, route="training", kind="loot", step="gather", kill=10,
   completeWindow=true,items={},results={["2.1"]=false}},
  {seq=13, session=1, at=24, route="training", kind="combat", step="gather", encounter=3, unit=3, solo=true, mob=705},
  {seq=14, session=1, at=30, route="training", kind="kill", step="gather", encounter=3, unit=3, solo=true, mob=705,
   eligible={["2.1"]={item=1,before=1,required=8}}},
  {seq=15, session=1, at=30, route="training", kind="peace", step="gather", encounter=3},
  {seq=16, session=1, at=31, route="training", kind="loot", step="gather", kill=14,
   completeWindow=true,items={[1]=1},results={["2.1"]=true}},
  {seq=17, session=1, at=32, route="training", kind="step", step="gather", task="objective", quest=2, action="PAUSE"},
  {seq=18, session=1, at=32, route="training", kind="xp", level=1,xp=150},
  {seq=19, session=1, at=32, route="training", kind="state", step="gather", level=1,xp=150,money=7,
   map=1,x=0.32,y=0.45,weapon=1, completed={}, inventory={[1]=2},
   active={[2]={goals={[1]={count=2, required=8}}}}}
 }}
}
