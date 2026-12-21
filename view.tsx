import {useState} from "react"
import {Context,Data,Translate} from "./client"

export function theme(tr:Translate){return {
 mark:"M3 25H29M6 21V14M12 21V6M18 21V11M24 21V3",
 eyebrow:tr("STAFFING & SLA","人手與服務時限"),title:tr("Queue replay","警報隊列重播"),review:tr("Workload","工作量"),
 samples:["01 高峰及缺勤","02 夜更缺少 L2","03 調整兩條規則","04 整體流量上升"]}}

function Volume({tr,data:c,update,report:r,time}:Context){
 const [staff,assign]=useState<Data>(Object.fromEntries(c.shifts.map((s:Data)=>[s.id,{l1:s.l1,l2:s.l2,...c.scenario.staffing[s.id]}])))
 const [rule,choose]=useState(""),[shift,period]=useState(""),[rate,change]=useState(150)
 const [changes,adjust]=useState<Data[]>(c.scenario.changes)
 const target=c.shifts.find((s:Data)=>s.id===shift)
 const opts={rule:rule||null,start:target?.start||c.shifts[0].start,end:target?.end||c.shifts.at(-1).end,percent:rate}
 const conflicts=changes.some(x=>(!x.rule||!opts.rule||x.rule===opts.rule)&&Date.parse(x.start)<Date.parse(opts.end)&&Date.parse(x.end)>Date.parse(opts.start))
 const apply=()=>update({...c,scenario:{staffing:staff,changes}})
 const valid=Object.values(staff).every(s=>[s.l1,s.l2].every(v=>Number.isInteger(v)&&v>=0&&v<=100))
 const all=tr("All rules","所有規則")
 return <section className="plot planner">
 <div className="between"><h3>{tr("Shift plan","更表")}</h3><button onClick={()=>update({...c,scenario:{staffing:{},changes:[]}})}>{tr("Use baseline","回復基準")}</button></div>
 <div className="staff"><small>{tr("SHIFT","更次")}</small><small>L1</small><small>L2</small></div>
 {c.shifts.map((s:Data)=><div key={s.id} className="staff"><div>{s.id}<span>{time(s.start)}</span></div>{["l1","l2"].map(k=>
 <input key={k} aria-label={s.id+" "+k} type="number" min="0" max="100" value={staff[s.id][k]} onChange={e=>assign({...staff,[s.id]:{...staff[s.id],[k]:e.target.value===""?"":Number(e.target.value)}})}/>)}</div>)}
 <h3>{tr("Volume adjustments","流量調整")}</h3>
 {changes.map((x,i)=><div key={i} className="adjust"><div><strong>{x.rule||all} · {x.percent}%</strong><span>{time(x.start)} → {time(x.end)}</span></div><button aria-label={"Remove "+(i+1)} onClick={()=>adjust(changes.filter((_,j)=>i!==j))}>×</button></div>)}
 <details><summary>{tr("Add a volume change","加入流量變化")}</summary>
 <div className="bar"><select aria-label="Rule" value={rule} onChange={e=>choose(e.target.value)}><option value="">{all}</option>
 {Array.from(new Set<string>(c.alerts.map((q:Data)=>q.rule))).map(q=><option key={q}>{q}</option>)}</select>
 <select aria-label="Shift" value={shift} onChange={e=>period(e.target.value)}><option value="">{tr("Entire run","全時段")}</option>{c.shifts.map((s:Data)=><option key={s.id}>{s.id}</option>)}</select></div>
 <label>{tr("Volume","流量")} {rate}% <input aria-label="Volume percent" type="range" min="0" max="300" step="5" value={rate} onChange={e=>change(+e.target.value)}/></label>
 <button disabled={conflicts} onClick={()=>adjust([...changes,opts])}>{tr("Add change","加入設定")}</button>
 {conflicts&&<p>{tr("Remove an overlapping adjustment first.","請先移除重疊設定。")}</p>}</details>
 <button className="primary" disabled={!valid} onClick={apply}>{tr("Replay plan","重播方案")} →</button>
 <p>{tr("Draft edits apply on replay.","重播後才會套用草稿。")} {r.scenario.arrivals} {tr("in current replay","宗在目前模擬中")}</p>
 </section>
}

function Chart({tr,time,report:r}:Context){
 const a=r.baseline,b=r.scenario
 const [index,select]=useState(32)
 const value=b.series[index],old=a.series[index],peak=Math.max(1,a.peak_open,b.peak_open)
 const pos=(i:number)=>i/48*612+34,level=(n:number)=>197-n/peak*168
 return <section className="plot chart">
 <h3>{tr("Open alerts over time","各時段未完成警報")}</h3>
 <div className="between"><div><strong className="accent">━ {tr("Scenario","情境")} {value.open}</strong>　<span className="muted">┄ {tr("Baseline","基準")} {old.open}</span></div><code>{time(value.time)}</code></div>
 <svg viewBox="0 0 660 225" role="img" aria-label={tr("Outstanding work at 49 sample points","49 個取樣點的待辦數量")}>
 {[peak,Math.floor(peak/2),0].map((n,i)=><g key={i}><line x1="34" x2="646" y1={level(n)} y2={level(n)} stroke="#35475c"/><text fill="#adbed0" x="27" y={level(n)+4} textAnchor="end" fontSize="12">{n}</text></g>)}
 {[a,b].map((p,j)=><polyline key={j} points={p.series.map((v:Data,i:number)=>pos(i)+","+level(v.open)).join(" ")} fill="none" stroke={j?"var(--accent)":"#b1bfd8"} strokeWidth="3" strokeDasharray={j?"none":"6 4"}/>)}
 <line x1={pos(index)} x2={pos(index)} y1="21" y2="197" stroke="#8c9db8"/>
 <circle cx={pos(index)} cy={level(value.open)} r="5.5" stroke="#fff" strokeWidth="2" fill="#1987bd"/>
 {[0,12,24,36,48].map(n=><text key={n} x={pos(n)} y="219" textAnchor={n===0?"start":n===48?"end":"middle"} fill="#adbed0" fontSize="13">{time(a.series[n].time).slice(-8,-3)}</text>)}
 </svg>
 <input className="cursor" aria-label="Replay time" type="range" min="0" max="48" value={index} onChange={e=>select(+e.target.value)}/>
 <div className="snapshot"><div>L1 {tr("waiting","等候")} <b>{value.l1_wait}</b></div><div>L2 {tr("waiting","等候")} <b>{value.l2_wait}</b></div><div>{tr("Working","處理中")} <b>{value.in_service}</b></div></div>
 <p>{tr("Move the cursor to inspect the queues. Metrics above cover the full run.","移動時間軸查看隊列。頂部數字涵蓋整段模擬。")}</p>
 </section>
}

export function Review(ctx:Context){
 const {tr,time,report:r,data:c}=ctx
 const a=r.baseline,b=r.scenario,offer=r.suggestion
 const [filter,choose]=useState("overdue")
 const [offset,page]=useState(0)
 const labels:Data={on_time:tr("On time","依時完成"),late:tr("Completed late","逾時完成"),overdue:tr("Overdue open","逾期待辦"),pending:tr("Pending","限期內待辦")}
 const rows=r.ledger.filter((e:Data)=>filter==="all"||e.status===filter)
 const value=(n:any,s="")=>n==null?"—":n+s
 const ratio=(x:Data)=>x.decided?x.breached+" / "+x.decided:"—"
 return <>
 <div className="between"><h2 className={b.meets_target?"good":"warn"}>{b.meets_target?tr("Within both targets","符合兩項目標"):tr("Capacity review needed","需要覆核人手")}</h2>
 <code>{tr("Breach target","逾時目標")} ≤ {c.target_breach_percent??5}% · {tr("Backlog","待辦")} ≤ {c.target_backlog??5}</code></div>
 <div className="metrics">{[tr("Arrivals","抵達"),tr("P95 wait · minutes","P95 等候分鐘"),tr("Breaches / known","逾時／已知"),tr("Backlog at close","期末待辦")].map((k,i)=><div key={k}><b>{[b.arrivals,value(b.p95_minutes),ratio(b),b.backlog][i]}</b>{k}</div>)}</div>
 <div className="split replay"><Chart {...ctx}/><Volume {...ctx}/></div>
 <h2>{tr("Operational comparison","運作比較")}</h2>
 <div className="scroll"><table><thead><tr>{[tr("Run","模擬"),tr("Arrivals","抵達"),tr("Started","已開始"),tr("Mean wait","平均等候"),tr("P95 wait","P95 等候"),tr("Breaches","逾時"),tr("Pending","限期內待辦"),tr("Backlog","待辦"),"L1 %","L2 %"].map(k=><th key={k}>{k}</th>)}</tr></thead>
 <tbody>{[a,b].map((x,i)=><tr key={i}><td>{i?tr("Scenario","情境"):tr("Baseline","基準")}</td><td>{x.arrivals}</td><td>{x.started}</td><td>{value(x.mean_minutes)}</td><td>{value(x.p95_minutes)}</td><td>{ratio(x)}</td><td>{x.states.pending}</td><td>{x.backlog}</td><td>{value(x.stages.l1.utilization)}</td><td>{value(x.stages.l2.utilization)}</td></tr>)}</tbody></table></div>
 <p>{tr("Wait times in minutes cover started alerts. Known outcomes include late completions and overdue open work. Pending cases have no final SLA result.","等候分鐘只計已開始處理的警報。逾時包括延遲完成及逾期待辦，限期內待辦尚未有最終結果。")}</p>
 <div className="callout"><small>{tr("STAFFING OPTIONS","增員方案")}</small>
 <h3>{offer?offer.l1+offer.l2?tr("Test per shift","每更試行")+" · +"+offer.l1+" L1 / +"+offer.l2+" L2":tr("No additional staff required in this run","本次模擬毋須增員"):tr("None of the tested additions meets both targets","未有增員方案可同時達標")}</h3>
 <p>{tr("These are uniform additions to the replayed plan. Check shift availability and rule quality separately.","增員設定套用到已重播方案的每一更。請另行核實更表及規則質素。")}</p></div>
 <div className="scroll"><table><thead><tr>{["L1 +","L2 +",tr("P95 min","P95 分鐘"),tr("Breaches","逾時"),tr("Rate","比率"),tr("Backlog","待辦"),tr("Targets","目標")].map(k=><th key={k}>{k}</th>)}</tr></thead><tbody>{r.offers.map((o:Data,i:number)=><tr key={i}><td>{o.l1}</td><td>{o.l2}</td><td>{value(o.p95_minutes)}</td><td>{ratio(o)}</td><td>{value(o.breach_percent,"%")}</td><td>{o.backlog}</td><td className={o.meets_target?"good":"warn"}>{o.meets_target?tr("Met","達標"):tr("Check","覆核")}</td></tr>)}</tbody></table></div>
 <div className="between"><h2>{tr("Alert timeline","警報時間線")}</h2><select aria-label="SLA status" value={filter} onChange={e=>{choose(e.target.value);page(0)}}><option value="all">{tr("All","全部")}</option>{Object.keys(labels).map(k=><option value={k} key={k}>{labels[k]} · {b.states[k]}</option>)}</select></div>
 <div className="scroll jobs"><table><thead><tr>{[tr("Alert","警報"),tr("Rule","規則"),tr("Status","狀態"),tr("Arrival","抵達"),"L1","L2",tr("Finish","完成"),tr("Deadline","到期")].map(k=><th key={k}>{k}</th>)}</tr></thead>
 <tbody>{rows.slice(offset,offset+12).map((e:Data,i:number)=><tr key={i}><td>{e.id} / {e.replica+1}</td><td>{e.rule}</td><td>{labels[e.status]}</td>{[e.arrived,e.started,e.escalated,e.completed,e.deadline].map((s,j)=><td key={j}>{time(s)}</td>)}</tr>)}</tbody></table></div>
 <div className="bar"><button disabled={!offset} onClick={()=>page(offset-12)}>←</button>{rows.length?offset+1:0}–{Math.min(offset+12,rows.length)} / {rows.length}<button disabled={offset+12>=rows.length} onClick={()=>page(offset+12)}>→</button></div>
 </>
}
