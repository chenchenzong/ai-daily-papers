import {useEffect, useMemo, useRef, useState} from "react";
import {Award, BookOpen, Bookmark, CalendarDays, Check, CheckCheck, ChevronDown, Clock3, Code2, Database, FileText, Globe2, Grid2X2, Layers3, List, Menu, Microscope, RefreshCw, Search, SlidersHorizontal, Target, UsersRound, X} from "lucide-react";
import {topics, researchProfile} from "./profile";
import type {Edition, Feed, Library, Paper, Topic, UpdateStatus} from "./types";
import {matchesVenue, VenueDetails, VenueMark, type VenueFilter} from "./venues";
import seedData from "./seed.json";

type View = "all" | "focus" | "library" | "saved" | "history";
type Sort = "recommended" | "newest" | "unread";
type Reader = {papers:Paper[]; index:number};
const seed=seedData as Edition;
const topicIcons={active:Target,openworld:Globe2,noise:Layers3,federated:UsersRound,foundation:BookOpen,uncertainty:Microscope};
const priorityLabels:Record<Paper["priority"],string>={focus:"重点阅读",explore:"选题拓展",background:"背景补读",candidate:"候选论文"};
const priorityOrder:Record<Paper["priority"],number>={focus:0,explore:1,background:2,candidate:3};
const defaultFeed:Feed={edition:seed,archive:[{date:seed.date,headline:seed.headline,paper_count:seed.papers.length}],schedule:{enabled:false,timezone:"Asia/Shanghai",hour:8},persisted:false};
const emptyLibrary:Library={schemaVersion:1,generatedAt:seed.generatedAt,papers:[]};
const emptyStatus:UpdateStatus={schemaVersion:1,generatedAt:seed.generatedAt,status:"ok",mode:"metadata-only",editionDate:seed.date,fetched:0,selected:seed.papers.length,librarySize:0,error:null};
const dataUrl=(path:string)=>`${import.meta.env.BASE_URL}data/${path}`;
const beijingDay=new Intl.DateTimeFormat("sv-SE",{timeZone:"Asia/Shanghai",year:"numeric",month:"2-digit",day:"2-digit"});
const clockTime=new Intl.DateTimeFormat("zh-CN",{timeZone:"Asia/Shanghai",hour:"2-digit",minute:"2-digit",hourCycle:"h23"});
const currentData=(path:string,now:number,signal?:AbortSignal)=>fetch(dataUrl(path)+"?v="+now,{cache:"no-store",signal});
const preferredKey="research-daily-preferred-topics-v1";
function initialVenueFilter():VenueFilter {
  const params=new URLSearchParams(window.location.search);
  if(params.get("view")!=="ccf")return "any";
  const status=params.get("status");
  return status==="verified"||status==="accepted"||status==="published"?status:"a";
}
const topicLabel=(paper:Paper)=>topics.find(t=>t.id===paper.topic)?.label;
const isGuide=(paper:Paper)=>paper.analysisStatus!=="metadata-only";
function searchIndex(p:Paper) {
  return [p.title,p.titleZh,p.abstract||p.summary,p.summary===p.abstract?"":p.summary,
    p.relevance,p.id,p.paperUrl,topicLabel(p),p.venue?.name,p.venue?.year,p.venue?.rank,
    ...p.tags,...p.authors].join(" ").toLowerCase().replaceAll("-"," ");
}

function timeLabel(value:string) {
  return new Intl.DateTimeFormat("zh-CN",{timeZone:"Asia/Shanghai",month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit",hour12:false}).format(new Date(value));
}
function sourceName(url:string) {
  try {const host=new URL(url).hostname;return host.includes("arxiv.org")?"arXiv":host.includes("openreview.net")?"OpenReview":host.replace(/^www\./,"");}
  catch {return "论文";}
}
function hasEarlierAnalysis(paper:Paper) {
  return paper.analysisStatus==="ai-enriched" && !!paper.analysisUpdatedAt && !!paper.updatedAt
    && paper.analysisUpdatedAt!==paper.updatedAt;
}
function analysisLabel(paper:Paper) {
  if(paper.analysisStatus==="metadata-only")return "原文摘要";
  if(paper.analysisStatus==="ai-enriched")return hasEarlierAnalysis(paper)?"旧版 AI 解读":"AI 解读";
  return "编辑导读";
}
function modelLabel(model:string) {
  return model==="@cf/openai/gpt-oss-120b"?"OpenAI GPT-OSS-120B · Cloudflare Workers AI":model;
}
function useNativeDialog(open:boolean) {
  const ref=useRef<HTMLDialogElement>(null);
  useEffect(()=>{const el=ref.current;if(!el)return;if(open&&!el.open)el.showModal();if(!open&&el.open)el.close();},[open]);
  return ref;
}

function PaperCard({paper,saved,read,onSave,onRead,onOpen,onTag}:{paper:Paper;saved:boolean;read:boolean;onSave:()=>void;onRead:()=>void;onOpen:()=>void;onTag:(tag:string)=>void}) {
  return <article className={"paper-card"+(paper.priority==="focus"?" is-focus":"")+(read?" is-read":"")}>
    <div className="card-meta">
      <span className={"priority priority-"+paper.priority}>{priorityLabels[paper.priority]}</span>
      <span className="paper-source">{topicLabel(paper)}</span>
      <time className="paper-date" dateTime={paper.date}>{paper.date.replaceAll("-",".")}</time>
      <span className={"analysis-note"+(paper.analysisStatus==="ai-enriched"?" ai":"")}>{analysisLabel(paper)}</span>
      <button className={"icon-button save-button"+(saved?" saved":"")} onClick={onSave} aria-label={(saved?"取消收藏：":"收藏：")+paper.titleZh} aria-pressed={saved} title={saved?"取消收藏":"收藏论文"}><Bookmark size={18} fill={saved?"currentColor":"none"}/></button>
    </div>
    {paper.venue&&<VenueMark venue={paper.venue}/>}
    <h3><button className="paper-title-button" onClick={onOpen}>{paper.titleZh}</button></h3>
    {paper.titleZh!==paper.title&&<p className="original-title" lang="en">{paper.title}</p>}
    <p className="authors" title={paper.authors.join(" · ")}>{paper.authors.join(" · ")}{paper.hasMoreAuthors?" 等":""}</p>
    <p className={"paper-summary"+(paper.analysisStatus==="ai-enriched"?" ai":"")}>{paper.summary}</p>
    <div className="relevance"><span className="relevance-label"><Target size={14}/>{paper.analysisStatus==="metadata-only"?"研究方向匹配":"与你的研究"}</span><p>{paper.relevance}</p></div>
    <div className="paper-tags">{paper.tags.slice(0,3).map(tag=><button className="tag-button" onClick={()=>onTag(tag)} key={tag} title={"筛选关键词："+tag}>{tag}</button>)}{paper.tags.length>3&&<button className="tag-button" onClick={onOpen}>+{paper.tags.length-3}</button>}</div>
    <div className="card-bottom">
      <button className="card-read-cta" onClick={onOpen}><BookOpen size={16}/>阅读详情</button>
      <a className="paper-link" href={paper.paperUrl} target="_blank" rel="noopener noreferrer">论文原文</a>
      <button className={"read-button"+(read?" done":"")} onClick={onRead} aria-pressed={read}>{read?<CheckCheck size={16}/>:<Check size={16}/>}<span>{read?"已读":"标为已读"}</span></button>
    </div>
  </article>;
}

export default function ResearchDashboard() {
  const [feed,setFeed]=useState<Feed>(defaultFeed);
  const [library,setLibrary]=useState<Library>(emptyLibrary);
  const [status,setStatus]=useState<UpdateStatus>(emptyStatus);
  const [venueFilter,setVenueFilter]=useState<VenueFilter>(initialVenueFilter);
  const [view,setView]=useState<View>(venueFilter==="any"?"all":"library");
  const [topic,setTopic]=useState("all");
  const [query,setQuery]=useState("");
  const [onlyUnread,setOnlyUnread]=useState(false);
  const [onlyFocus,setOnlyFocus]=useState(false);
  const [onlyGuides,setOnlyGuides]=useState(false);
  const [preferred,setPreferred]=useState<Topic[]>([]);
  const [libraryLoading,setLibraryLoading]=useState(false);
  const [libraryError,setLibraryError]=useState(false);
  const [libraryVersion,setLibraryVersion]=useState(0);
  const [sort,setSort]=useState<Sort>("recommended");
  const [layout,setLayout]=useState<"grid"|"list">("grid");
  const [saved,setSaved]=useState<Record<string,Paper>>({});
  const [read,setRead]=useState<string[]>([]);
  const [loading,setLoading]=useState(true);
  const [now,setNow]=useState(Date.now);
  const [lastChecked,setLastChecked]=useState(0);
  const lastRequest=useRef(0);
  const [error,setError]=useState("");
  const [toast,setToast]=useState<{text:string;id:number}|null>(null);
  const [showProfile,setShowProfile]=useState(false);
  const [mobileNav,setMobileNav]=useState(false);
  const [digestOpen,setDigestOpen]=useState(false);
  const [reader,setReader]=useState<Reader|null>(null);
  const [shown,setShown]=useState(48);
  const searchRef=useRef<HTMLInputElement>(null);
  const readerContent=useRef<HTMLDivElement>(null);
  const loadId=useRef(0);
  const profileDialog=useNativeDialog(showProfile);
  const readerDialog=useNativeDialog(!!reader);
  const mobileDialog=useNativeDialog(mobileNav);
  const activePaper=reader?.papers[reader.index];
  const reading=!!reader;
  const latestDate=feed.archive[0]?.date??feed.edition.date;
  const historical=feed.edition.date<latestDate;
  const today=beijingDay.format(now);
  const expectedTime=String(feed.schedule.hour).padStart(2,"0")+":00";
  const awaitingToday=feed.persisted&&latestDate<today&&now>=Date.parse(today+"T"+expectedTime+":00+08:00");

  async function load(date?:string) {
    const id=++loadId.current;
    setLoading(true);setError("");
    try {
      if(date) {
        const response=await fetch(dataUrl(`editions/${encodeURIComponent(date)}.json`),{cache:"no-store"});
        if(!response.ok)throw new Error("读取日报失败");
        const edition:Edition=await response.json();
        if(id===loadId.current)setFeed(current=>({...current,edition}));
      } else {
        const requested=Date.now();
        lastRequest.current=requested;
        const [feedResponse,statusResponse]=await Promise.all([
          currentData("feed.json",requested),
          currentData("status.json",requested).catch(()=>null),
        ]);
        if(!feedResponse.ok)throw new Error("读取日报失败");
        const nextFeed:Feed=await feedResponse.json();
        const nextStatus:UpdateStatus=statusResponse?.ok?await statusResponse.json().catch(()=>emptyStatus):emptyStatus;
        if(id===loadId.current){
          setFeed(nextFeed);setStatus(nextStatus);setLibraryVersion(n=>n+1);
          setLastChecked(requested);setNow(requested);
        }
      }
    } catch {if(id===loadId.current)setError("暂时无法同步最新内容，已保留当前日报。你可以稍后重试。");}
    finally {if(id===loadId.current)setLoading(false);}
  }
  // Check only the small status file while waiting for a new edition. Leave archived
  // dates and open readers alone. A manual date change always takes precedence.
  useEffect(()=>{
    if(loading||reading||historical)return;
    const request=new AbortController();
    async function check(){
      if(document.hidden)return;
      const time=Date.now();
      setNow(time);
      if(beijingDay.format(time)<=latestDate||time-lastRequest.current<60000)return;
      lastRequest.current=time;
      const id=loadId.current;
      try {
        const response=await currentData("status.json",time,request.signal);
        if(!response.ok)return;
        const next:UpdateStatus=await response.json();
        if(request.signal.aborted||id!==loadId.current||!next.editionDate||next.status!=="ok")return;
        if(next.editionDate>latestDate)void load();
        else setLastChecked(time);
      } catch { /* Keep the last successful check time and retry on the next tick. */ }
    }
    void check();
    const timer=window.setInterval(check,5*60*1000);
    document.addEventListener("visibilitychange",check);
    window.addEventListener("focus",check);
    window.addEventListener("pageshow",check);
    return ()=>{
      request.abort();window.clearInterval(timer);
      document.removeEventListener("visibilitychange",check);
      window.removeEventListener("focus",check);
      window.removeEventListener("pageshow",check);
    };
  },[loading,reading,historical,latestDate]);
  // The daily edition is small. Fetch the multi-megabyte archive only when readers use it.
  const needsLibrary=view==="library" || (view==="saved"&&Object.keys(saved).length>0);
  const loadedVersion=useRef(-1);
  useEffect(()=>{
    if(loading || !needsLibrary || loadedVersion.current===libraryVersion)return;
    const request=new AbortController();
    setLibraryLoading(true);setLibraryError(false);
    fetch(dataUrl("library.json"),{cache:"no-cache",signal:request.signal})
      .then(response=>{if(!response.ok)throw new Error();return response.json();})
      .then((data:Library)=>{
        if(request.signal.aborted)return;
        if(!Array.isArray(data.papers))throw new Error();
        loadedVersion.current=libraryVersion;
        setLibrary(data);
      })
      .catch(()=>{if(!request.signal.aborted)setLibraryError(true);})
      .finally(()=>{if(!request.signal.aborted)setLibraryLoading(false);});
    return ()=>request.abort();
  },[needsLibrary,libraryVersion,loading]);
  useEffect(()=>{
    void load();
    try {
      const a=JSON.parse(localStorage.getItem("research-daily-saved-v1")||"{}");
      if(a&&typeof a==="object"&&!Array.isArray(a))setSaved(a);
      const b=JSON.parse(localStorage.getItem("research-daily-read-v1")||"[]");
      if(Array.isArray(b))setRead(b.filter(x=>typeof x==="string"));
      const l=localStorage.getItem("research-daily-layout-v4");
      if(l==="list"||(!l&&localStorage.getItem("research-daily-density-v2")==="compact"))setLayout("list");
      const s=localStorage.getItem("research-daily-sort-v4");
      if(s==="recommended"||s==="newest"||s==="unread")setSort(s);
      const pins=JSON.parse(localStorage.getItem(preferredKey)||"[]");
      if(Array.isArray(pins))setPreferred(topics.filter(t=>pins.includes(t.id)).map(t=>t.id));
    } catch {}
    return()=>{loadId.current++;};
  },[]);
  useEffect(()=>{if(!toast)return;const timer=setTimeout(()=>setToast(null),3200);return()=>clearTimeout(timer);},[toast]);
  useEffect(()=>{
    const handler=(e:KeyboardEvent)=>{
      const target=e.target as HTMLElement;
      if(reader||showProfile||mobileNav||target?.isContentEditable||/^(INPUT|TEXTAREA|SELECT)$/.test(target?.tagName||""))return;
      if(e.key==="/"&&!e.ctrlKey&&!e.metaKey&&!e.altKey&&view!=="history"){e.preventDefault();searchRef.current?.focus();}
    };
    document.addEventListener("keydown",handler);return()=>document.removeEventListener("keydown",handler);
  },[reader,showProfile,mobileNav,view]);

  function notify(text:string){setToast({text,id:Date.now()});}
  function savePaper(paper:Paper) {
    const next={...saved};const existed=!!next[paper.id];
    if(existed)delete next[paper.id];else next[paper.id]=paper;
    setSaved(next);
    try {localStorage.setItem("research-daily-saved-v1",JSON.stringify(next));notify(existed?"已取消收藏":"已加入我的收藏");}
    catch {setError("浏览器无法保留收藏，本次浏览期间仍可查看。请检查存储权限。");}
  }
  function toggleRead(id:string) {
    const existed=read.includes(id);const next=existed?read.filter(x=>x!==id):[...read,id];setRead(next);
    try {localStorage.setItem("research-daily-read-v1",JSON.stringify(next));notify(existed?"已恢复为未读":"已标为已读");}
    catch {setError("浏览器无法保留已读状态，请检查存储权限。");}
  }
  function changeLayout(next:typeof layout){setLayout(next);try{localStorage.setItem("research-daily-layout-v4",next);}catch{}}
  function changeSort(next:Sort){setSort(next);try{localStorage.setItem("research-daily-sort-v4",next);}catch{}}
  function navigate(next:View,nextTopic="all"){
    setView(next);setTopic(nextTopic);setQuery("");setOnlyUnread(false);setOnlyFocus(false);setMobileNav(false);setDigestOpen(false);setShown(48);
    setVenueFilter("any");setOnlyGuides(false);
    window.scrollTo({top:0,behavior:"instant"});
  }
  async function selectDate(date:string){navigate("all");await load(date);}
  function clearFilters(){setTopic("all");setQuery("");setOnlyUnread(false);setOnlyFocus(false);setVenueFilter("any");setOnlyGuides(false);setShown(48);if(view==="focus")setView("all");}
  function prefer(id:Topic) {
    const next=preferred.includes(id)?preferred.filter(t=>t!==id):[...preferred,id];
    setPreferred(next);
    try {localStorage.setItem(preferredKey,JSON.stringify(next));}
    catch {setError("无法保存方向偏好，本次浏览仍然有效。");}
  }
  function chooseTopic(id:Topic) {
    if(view==="history"){navigate("all",id);return;}
    setTopic(topic===id?"all":id);setShown(48);setMobileNav(false);
    document.getElementById("papers")?.scrollIntoView({block:"start"});
  }
  function toggleFocus(){if(view==="focus"){setView("all");setOnlyFocus(false);}else setOnlyFocus(!onlyFocus);}
  function selectTag(tag:string){setQuery(tag);searchRef.current?.focus();}
  function stepReader(direction:number){
    setReader(prev=>prev?{...prev,index:Math.max(0,Math.min(prev.papers.length-1,prev.index+direction))}:null);
    readerContent.current?.scrollTo({top:0});
  }

  const sourcePapers=useMemo(()=>{
    if(view!=="saved")return view==="library"?library.papers:feed.edition.papers;
    const byId=new Map(library.papers.map(p=>[p.id,p]));
    return Object.values(saved).map(p=>{
      const latest=byId.get(p.id);
      if(!latest)return p;
      if(isGuide(p)&&!isGuide(latest))return {...p,venue:latest.venue};
      return latest;
    });
  },[view,saved,library,feed]);
  const isFocus=view==="focus"||onlyFocus;
  const inCcf=view==="library"&&venueFilter!=="any";
  useEffect(()=>{
    // Keep the publication tab bookmarkable without putting searches or personal preferences in URLs.
    const url=new URL(window.location.href);
    if(inCcf){
      url.searchParams.set("view","ccf");
      if(venueFilter==="a")url.searchParams.delete("status");
      else url.searchParams.set("status",venueFilter);
    }else if(url.searchParams.get("view")==="ccf"){
      url.searchParams.delete("view");
      url.searchParams.delete("status");
    }
    if(url.href!==window.location.href)window.history.replaceState(window.history.state,"",url);
  },[inCcf,venueFilter]);
  const readSet=useMemo(()=>new Set(read),[read]);
  const textIndex=useMemo(()=>new Map(sourcePapers.map(p=>[p.id,searchIndex(p)])),[sourcePapers]);
  const baseMatches=useMemo(()=>{
    const terms=query.trim().toLowerCase().replace(/arxiv\s*[:：]\s*/g,"").replace(/(\d{4}\.\d{4,5})v\d+\b/g,"$1").replace(/ccf[- ]?a\b/g,"ccf a").replaceAll("-"," ").split(/\s+/).filter(Boolean);
    return sourcePapers.filter(p=>(!isFocus||p.priority==="focus")
      && (!onlyUnread||!readSet.has(p.id)) && (!onlyGuides||isGuide(p))
      && terms.every(term=>textIndex.get(p.id)?.includes(term)));
  },[sourcePapers,textIndex,isFocus,onlyUnread,onlyGuides,readSet,query]);
  const matchingTopic=baseMatches.filter(p=>topic==="all"||p.topic===topic);
  const countFor=(filter:VenueFilter)=>matchingTopic.filter(p=>matchesVenue(p.venue,filter)).length;
  const topicPapers=useMemo(()=>baseMatches.filter(p=>matchesVenue(p.venue,venueFilter)),[baseMatches,venueFilter]);
  const topicCount=(id:string)=>topicPapers.filter(p=>p.topic===id).length;
  const papers=useMemo(()=>{
    const result=topicPapers.filter(p=>topic==="all"||p.topic===topic);
    result.sort((a,b)=>{
      if(sort==="newest")return b.date.localeCompare(a.date)||priorityOrder[a.priority]-priorityOrder[b.priority];
      if(sort==="unread" && readSet.has(a.id)!==readSet.has(b.id))return Number(readSet.has(a.id))-Number(readSet.has(b.id));
      if(inCcf&&a.venue?.status!==b.venue?.status)return a.venue?.status==="published"?-1:1;
      if(preferred.includes(a.topic)!==preferred.includes(b.topic))return Number(preferred.includes(b.topic))-Number(preferred.includes(a.topic));
      return priorityOrder[a.priority]-priorityOrder[b.priority]||(b.score??0)-(a.score??0)||b.date.localeCompare(a.date);
    });
    return result;
  },[topicPapers,readSet,topic,sort,preferred,inCcf]);
  const visiblePapers=view==="library"?papers.slice(0,shown):papers;
  const focusCount=feed.edition.papers.filter(p=>p.priority==="focus").length;
  const inLibrary=needsLibrary&&(loading||libraryLoading||(loadedVersion.current!==libraryVersion&&!libraryError));
  const scope=feed.edition.selection;
  const nextUnread=papers.findIndex(p=>!readSet.has(p.id));
  const sourceUnread=papers.filter(p=>!readSet.has(p.id)).length;
  const readCount=feed.edition.papers.filter(p=>read.includes(p.id)).length;
  const analyzedCount=library.papers.filter(p=>!p.analysisStatus||p.analysisStatus==="ai-enriched"||p.analysisStatus==="human-reviewed").length;
  const displayedTitle=inCcf?"CCF A 论文":view==="saved"?"我的收藏":view==="library"?"全部论文库":view==="history"?"历史日报":view==="focus"?"重点阅读":"本期论文";
  const hasFilters=!!query.trim()||topic!=="all"||onlyUnread||isFocus||venueFilter!=="any"||onlyGuides;
  const weekday=new Intl.DateTimeFormat("zh-CN",{weekday:"long",timeZone:"Asia/Shanghai"}).format(new Date(feed.edition.date+"T12:00:00+08:00"));

  function navigationContent(mobile=false) {
    return <div className="sidebar-content">
      <div className="brand-row"><a href={import.meta.env.BASE_URL} className="brand" aria-label="科研日报首页"><span className="brand-mark"><BookOpen size={23}/></span><span className="brand-copy"><strong>科研日报</strong><small>RESEARCH DAILY</small></span></a>{mobile&&<button className="icon-button mobile-close" onClick={()=>setMobileNav(false)} aria-label="关闭导航"><X size={20}/></button>}</div>
      <p className="personal-label">辰辰的科研阅读空间</p>
      <nav className="main-nav" aria-label={mobile?"移动主导航":"主导航"}>
        <button className={view==="all"?"active":""} aria-current={view==="all"?"page":undefined} onClick={()=>{navigate("all");if(feed.archive[0]&&feed.edition.date!==feed.archive[0].date)void load();}}><FileText size={18}/><span>本期论文</span><span className="nav-count">{feed.edition.papers.length}</span></button>
        <button className={view==="focus"?"active":""} aria-current={view==="focus"?"page":undefined} onClick={()=>navigate("focus")}><Target size={18}/><span>重点阅读</span><span className="nav-count">{focusCount}</span></button>
        <button className={view==="library"&&!inCcf?"active":""} aria-current={view==="library"&&!inCcf?"page":undefined} onClick={()=>navigate("library")}><Database size={18}/><span>全部论文库</span><span className="nav-count">{status.librarySize||library.papers.length||"–"}</span></button>
        <button className={inCcf?"active":""} aria-current={inCcf?"page":undefined} onClick={()=>{navigate("library");setVenueFilter("a");}}>
          <Award size={18}/><span>CCF A 论文</span><span className="nav-count">{status.ccfACount??(library.papers.length?library.papers.filter(p=>p.venue).length:"")}</span>
        </button>
        <button className={view==="saved"?"active":""} aria-current={view==="saved"?"page":undefined} onClick={()=>navigate("saved")}><Bookmark size={18}/><span>我的收藏</span><span className="nav-count">{Object.keys(saved).length}</span></button>
        <button className={view==="history"?"active":""} aria-current={view==="history"?"page":undefined} onClick={()=>navigate("history")}><CalendarDays size={18}/><span>历史日报</span></button>
      </nav>
      <div className="nav-section-title">研究方向</div>
      <nav className="topic-nav" aria-label={mobile?"移动研究方向":"研究方向"}>{topics.map(t=>{
        const Icon=topicIcons[t.id];
        return <button aria-pressed={topic===t.id&&view!=="history"} className={topic===t.id&&view!=="history"?"active":""} key={t.id} onClick={()=>chooseTopic(t.id)}>
          <Icon size={17}/><span>{t.label}</span>
          {preferred.includes(t.id)&&<span className="pin-dot" aria-label="优先方向"/>}
          {view!=="history"&&<span className="nav-count">{inLibrary?"–":topicCount(t.id)}</span>}
        </button>;
      })}</nav>
      <button className="profile-entry" onClick={()=>{if(mobileDialog.current?.open)mobileDialog.current.close();setMobileNav(false);setShowProfile(true);}}><SlidersHorizontal size={17}/>研究画像与偏好</button>
      <div className="sidebar-bottom"><div className="avatar">辰</div><div className="sidebar-owner"><strong>宗辰辰</strong><span>开放环境 · 鲁棒主动学习</span></div></div>
    </div>;
  }

  return <div className="app-shell">
    <a className="skip-link" href="#papers">跳到论文列表</a>
    <aside className="sidebar">{navigationContent()}</aside>
    <main className="main-area">
      <header className="topbar">
        <div className="breadcrumb"><button className="icon-button mobile-menu" onClick={()=>setMobileNav(true)} aria-label="打开导航"><Menu size={22}/></button><span>个人研究空间</span><span className="breadcrumb-divider">/</span><strong>{displayedTitle}</strong></div>
        <div className="topbar-right"><div className="schedule-label"><Clock3 size={15}/><span>{loading?"正在同步":feed.schedule.enabled?"每日 "+expectedTime+" 左右":"自动更新准备中"}</span><small>北京时间</small></div><button className="profile-button" onClick={()=>setShowProfile(true)} aria-label="查看研究画像"><SlidersHorizontal size={17}/><span>研究画像</span></button></div>
      </header>
      <div className="main-content">
        <section className="hero">
          <div className="hero-text">
            <h1>{inCcf?"CCF A 会议与期刊":view==="saved"?"我的收藏":view==="library"?"全部论文库":view==="history"?"历史日报":view==="focus"?"重点阅读":"本期研究速览"}</h1>
            <p className="hero-subtitle">{inCcf?"按 CCF 第七版标注。录用和发表分开展示，点击论文上的标记可核对来源。":view==="saved"?"收藏与已读状态保存在当前浏览器。":view==="library"?"跨日期搜索题名、摘要、作者、arXiv 编号或会议期刊。":view==="history"?"按日期回看每日选文与研究导读。":
              scope?`近 ${scope.windowDays} 天检索到 ${scope.candidates} 篇相关候选，本期收录 ${feed.edition.papers.length} 篇，${focusCount} 篇重点阅读。`:
              `本期收录 ${feed.edition.papers.length} 篇，${focusCount} 篇重点阅读。`}</p>
          </div>
          {(view==="all"||view==="focus")&&<div className="edition-date"><span>当前日报 · {weekday}</span><div className="date-select"><CalendarDays size={17}/><select value={feed.edition.date} onChange={e=>selectDate(e.target.value)} aria-label="选择日报日期" disabled={loading}>{feed.archive.map(a=><option key={a.date} value={a.date}>{a.date.replaceAll("-",".")}</option>)}</select><ChevronDown size={15}/></div></div>}
        </section>

        {(view==="all"||view==="focus")&&(historical||awaitingToday)&&<div className={"notice edition-notice"+(historical?" archived":"")} role="status">
          <span>{historical?`正在查看 ${feed.edition.date.replaceAll("-",".")} 的历史日报。`:`今日日报暂未更新，当前最新一期为 ${latestDate.replaceAll("-",".")}。`}
            {!historical&&lastChecked>0&&beijingDay.format(lastChecked)===today&&<small>北京时间 {clockTime.format(lastChecked)} 已检查</small>}
          </span>
          <button disabled={loading} onClick={()=>load()}><RefreshCw size={14}/>{loading?"同步中":historical?"回到最新":"检查更新"}</button>
        </div>}

        {(view==="all"||view==="focus")&&<section className="digest-intro" aria-label="本期导读">
          <div className="intro-icon"><BookOpen size={20}/></div>
          <div className="digest-copy"><div className="digest-heading"><span className="section-kicker">本期导读</span><h2>{feed.edition.headline}</h2></div><p id="digest-summary" className={"digest-summary"+(digestOpen?" expanded":"")}>{feed.edition.summary}</p><button className="digest-toggle" onClick={()=>setDigestOpen(!digestOpen)} aria-expanded={digestOpen} aria-controls="digest-summary">{digestOpen?"收起导读":"完整导读"}<ChevronDown size={14}/></button></div>
          <div className="brief-action">
            <span>已读 {readCount} / {feed.edition.papers.length}</span>
            <progress value={readCount} max={Math.max(feed.edition.papers.length,1)} aria-label="本期阅读进度"/>
            {nextUnread>=0?<button onClick={()=>setReader({papers,index:nextUnread})}>{readCount?"继续阅读":"开始阅读"} <BookOpen size={15}/></button>:
              <span>{feed.edition.papers.length&&readCount===feed.edition.papers.length?"本期已读完":"当前无未读"}</span>}
          </div>
        </section>}
        {error&&<div className="notice" role="alert"><span>{error}</span><button onClick={()=>load()}>重新同步</button></div>}
        {needsLibrary&&libraryError&&<div className="notice" role="alert">论文库暂时未能同步，已保留可用内容。<button onClick={()=>setLibraryVersion(n=>n+1)}>重新加载</button></div>}

        {view!=="history"&&<div className="reading-toolbar">
          <div className="toolbar-main">
            <div className="search-field"><Search size={18}/><input ref={searchRef} type="search" value={query} onChange={e=>{setQuery(e.target.value);setShown(48);}} placeholder={view==="saved"?"搜索收藏中的论文、方法或关键词":view==="library"?"搜索题名、研究方向、作者、会议或 arXiv 编号":"搜索论文、方法或会议，支持多个关键词"} aria-label="搜索论文"/>{query?<button className="icon-button" onClick={()=>{setQuery("");searchRef.current?.focus();}} aria-label="清空搜索"><X size={16}/></button>:<kbd className="search-shortcut" title="按斜杠键搜索">/</kbd>}</div>
            <div className="sort-select"><select aria-label="论文排序" value={sort} onChange={e=>changeSort(e.target.value as Sort)}><option value="recommended">推荐顺序</option><option value="newest">提交日期最新</option><option value="unread">未读优先</option></select><ChevronDown size={15}/></div>
            <div className="view-toggle" role="group" aria-label="论文显示方式"><button className={layout==="grid"?"selected":""} aria-label="卡片视图" aria-pressed={layout==="grid"} title="卡片视图" onClick={()=>changeLayout("grid")}><Grid2X2 size={18}/></button><button className={layout==="list"?"selected":""} aria-label="列表视图" aria-pressed={layout==="list"} title="列表视图" onClick={()=>changeLayout("list")}><List size={19}/></button></div>
          </div>
          <div className="toolbar-filters">
            <div className="topic-select"><Layers3 size={16}/><select aria-label="筛选研究方向" value={topic} onChange={e=>setTopic(e.target.value)}><option value="all">全部方向</option>{topics.map(t=><option key={t.id} value={t.id}>{t.label} ({topicCount(t.id)})</option>)}</select><ChevronDown size={14}/></div>
            <div className={"topic-select venue-select"+(venueFilter!=="any"?" active":"")}>
              <select aria-label="筛选 CCF A 发表与录用状态" value={venueFilter} onChange={e=>{setVenueFilter(e.target.value as VenueFilter);setShown(48);}}>
                <option value="any">全部发表状态</option>
                <option value="a">CCF A 全部 ({countFor("a")})</option>
                <option value="published">CCF A 已发表 ({countFor("published")})</option>
                <option value="verified">已核实发表 ({countFor("verified")})</option>
                <option value="accepted">作者注明录用 ({countFor("accepted")})</option>
              </select><ChevronDown size={14}/>
            </div>
            <div className="state-filters">
              <button className="filter-chip" aria-pressed={onlyUnread} onClick={()=>setOnlyUnread(!onlyUnread)}>未读<span>{sourceUnread}</span></button>
              <button className="filter-chip" aria-pressed={isFocus} onClick={toggleFocus}><Target size={14}/>重点</button>
              <button className="filter-chip" aria-pressed={onlyGuides} onClick={()=>setOnlyGuides(!onlyGuides)}>有中文解读</button>
            </div>
            {hasFilters&&<button className="reset-filters" onClick={clearFilters}><X size={14}/>清除筛选</button>}
          </div>
        </div>}

        {inCcf&&!inLibrary&&<section className="library-summary" aria-label="CCF A 分类筛选">
          {([["a","全部标记"],["verified","已核实发表"],["accepted","作者注明录用"]] as const).map(([filter,label])=>
            <button key={filter} className="library-stat" aria-pressed={venueFilter===filter} onClick={()=>{setVenueFilter(filter);setShown(48);}}><strong>{countFor(filter)}</strong><span>{label}</span></button>
          )}
        </section>}
        {view==="library"&&!inCcf&&!inLibrary&&library.papers.length>0&&<section className="library-summary" aria-label="论文库状态">
          <div className="library-stat"><strong>{status.librarySize||library.papers.length}</strong><span>累计候选论文</span></div>
          <div className="library-stat"><strong>{analyzedCount}</strong><span>已完成结构化解读</span></div>
          <div className="library-stat"><strong>{Math.max(0,library.papers.length-analyzedCount)}</strong><span>仅有原文摘要</span></div>
        </section>}

        <section className="feed-section" id="papers" aria-label={displayedTitle} aria-busy={loading||inLibrary}>
          <div className="feed-heading">
            <div><h2>{displayedTitle}<span className="feed-count">{view==="history"?feed.archive.length+" 期":papers.length+" 篇"}</span></h2>
              <p className="view-caption">{view==="history"?"每期内容独立保留。":view==="saved"?"跨日报收藏 · 保存在当前浏览器":view==="library"?(hasFilters?"匹配 "+papers.length+" / "+sourcePapers.length+" 篇":"跨日期候选库 · 每次先显示 "+Math.min(shown,papers.length)+" 篇"):hasFilters?"显示 "+papers.length+" / "+sourcePapers.length+" 篇 · 已应用筛选":"本期已读 "+readCount+" / "+feed.edition.papers.length+" 篇 · 可切换日期回看"}</p>
            </div>
            <div className="results-meta"><span>{loading||inLibrary?"同步中":"更新于 "+timeLabel(view==="library"?library.generatedAt:feed.edition.generatedAt)}</span><button className={"icon-button refresh"+(loading?" spinning":"")} disabled={loading} onClick={()=>load()} aria-label="同步最新数据" title="同步最新数据"><RefreshCw size={16}/></button></div>
          </div>
          {view==="history"?<div className="archive-grid">{feed.archive.map(a=><button className="archive-card" key={a.date} onClick={()=>selectDate(a.date)}><CalendarDays size={23}/><strong>{a.date.replaceAll("-",".")}</strong><p>{a.headline}</p><span>{a.paper_count} 篇本期收录</span></button>)}</div>
          :inLibrary&&!sourcePapers.length?<div className="library-loading" role="status">正在加载论文库…</div>
          :papers.length?<><div className={"paper-grid"+(layout==="list"?" list-view":"")}>{visiblePapers.map((p,index)=><PaperCard key={p.id} paper={p} saved={!!saved[p.id]} read={readSet.has(p.id)} onSave={()=>savePaper(p)} onRead={()=>toggleRead(p.id)} onOpen={()=>setReader({papers,index})} onTag={selectTag}/>)}</div>{view==="library"&&shown<papers.length&&<div className="load-more"><button onClick={()=>setShown(value=>value+48)}>继续加载（剩余 {papers.length-shown} 篇）</button></div>}</>
          :<div className="empty-state"><BookOpen size={35}/><h3>{view==="saved"&&Object.keys(saved).length===0?"把值得再读的论文留在这里":onlyUnread?"当前筛选下没有未读论文":"没有找到符合条件的论文"}</h3>
            <p>{view==="saved"&&Object.keys(saved).length===0?"点击论文右上角的收藏图标，建立自己的阅读清单。":venueFilter!=="any"?"只展示有明确依据的 CCF A 记录。未标注的论文也可能已发表。":"可以调整关键词、研究方向或阅读状态。"}</p>
            <div className="empty-actions">
              {view!=="library"&&<button className="clear-button" onClick={()=>{setView("library");setShown(48);setOnlyFocus(false);setOnlyUnread(false);}}>在全部论文库中查找</button>}
              <button className="clear-button" onClick={()=>hasFilters?clearFilters():navigate("all")}>{hasFilters?"清除筛选":"浏览本期论文"}</button>
            </div></div>}
        </section>
        <footer className="page-footer"><div className="footer-meta"><span><BookOpen size={15}/>辰辰的科研日报</span><span className="storage-note">收藏与已读状态仅保存在当前浏览器</span></div><p>{feed.edition.searchWindow}</p><p>每日由 GitHub Actions 自动检索。AI 解读基于摘要并保留原始日期与来源，方法和结论以论文原文为准。</p></footer>
      </div>
    </main>

    <dialog ref={readerDialog} className="reader-dialog" aria-labelledby="reader-title" onCancel={()=>setReader(null)} onClose={()=>setReader(null)} onClick={e=>{if(e.target===e.currentTarget)setReader(null);}} onKeyDown={e=>{if(e.altKey||e.metaKey||e.ctrlKey)return;if(e.key==="ArrowRight"){e.preventDefault();stepReader(1);}if(e.key==="ArrowLeft"){e.preventDefault();stepReader(-1);}}}>
      {reader&&activePaper&&<div className="reader-shell">
        <header className="reader-header"><div className="reader-heading"><BookOpen size={18}/><span>论文阅读</span><span className="reader-index">{reader.index+1} / {reader.papers.length}</span></div><button className="icon-button" autoFocus onClick={()=>setReader(null)} aria-label="关闭论文阅读"><X size={22}/></button></header>
        <div className="reader-content" ref={readerContent}>
          <div className="reader-meta"><span className={"priority priority-"+activePaper.priority}>{priorityLabels[activePaper.priority]}</span><span>{topics.find(t=>t.id===activePaper.topic)?.label}</span><time dateTime={activePaper.date}>{activePaper.date.replaceAll("-",".")}</time></div>
          <h2 className="reader-title" id="reader-title">{activePaper.titleZh}</h2>
          {activePaper.titleZh!==activePaper.title&&<p className="reader-original" lang="en">{activePaper.title}</p>}
          <p className="reader-authors">{activePaper.authors.join(" · ")}{activePaper.hasMoreAuthors?" 等":""}</p>
          <div className="reader-actions"><a className="reader-external" href={activePaper.paperUrl} target="_blank" rel="noopener noreferrer"><FileText size={16}/>论文原文</a>{activePaper.pdfUrl&&<a className="reader-external" href={activePaper.pdfUrl} target="_blank" rel="noopener noreferrer">PDF</a>}{activePaper.codeUrl&&<a className="reader-external" href={activePaper.codeUrl} target="_blank" rel="noopener noreferrer"><Code2 size={16}/>代码</a>}<button className={"reader-save"+(saved[activePaper.id]?" saved":"")} onClick={()=>savePaper(activePaper)} aria-pressed={!!saved[activePaper.id]}><Bookmark size={16} fill={saved[activePaper.id]?"currentColor":"none"}/>{saved[activePaper.id]?"已收藏":"收藏论文"}</button></div>
          {activePaper.venue&&<VenueDetails venue={activePaper.venue}/>}
          <section className="reader-section">
            <h3 className="reader-label">{analysisLabel(activePaper)}</h3>
            {hasEarlierAnalysis(activePaper)&&<p className="revision-note">论文已更新。以下解读基于早期版本，请对照最新摘要核实。</p>}
            <p className="reader-summary">{activePaper.analysisStatus==="metadata-only" ? activePaper.abstract||activePaper.summary : activePaper.summary}</p>
          </section>
          <section className="reader-section reader-insight"><h3 className="reader-label"><Target size={17}/>{activePaper.analysisStatus==="metadata-only"?"研究方向匹配":"与你研究的联系"}</h3><p>{activePaper.relevance}</p></section>
          <section className="reader-section"><h3 className="reader-label">精读时关注</h3><p>{activePaper.readingHint}</p></section>
          {activePaper.analysisStatus!=="metadata-only"&&activePaper.abstract&&<details className="reader-section original-abstract" key={activePaper.id}>
            <summary>对照原文摘要</summary>
            <p lang="en">{activePaper.abstract}</p>
          </details>}
          <section className="reader-section">
            <h3 className="reader-label">来源与依据</h3>
            <dl className="reader-dl">
              <div><dt>内容依据</dt><dd>{activePaper.analysisStatus==="metadata-only"?"原文摘要与关键词匹配":activePaper.readBasis==="fulltext"?"论文全文关键部分":"论文摘要"}</dd></div>
              {activePaper.analysisStatus==="ai-enriched"&&activePaper.analysisModel&&<div><dt>解读来源</dt><dd>{modelLabel(activePaper.analysisModel)}</dd></div>}
              <div><dt>日期含义</dt><dd>{activePaper.dateType}</dd></div>
              <div><dt>收录说明</dt><dd>{activePaper.venue?"保留 arXiv 首次提交日期，发表和录用信息单独标注。":activePaper.publicationNote}</dd></div>
            </dl>
            <div className="source-links">{activePaper.sources.map((url,i)=><a href={url} target="_blank" rel="noopener noreferrer" key={url}>来源 {i+1} · {sourceName(url)}</a>)}</div>
          </section>
          <div className="paper-tags">{activePaper.tags.map(tag=><span className="tag-button" key={tag}>{tag}</span>)}</div>
        </div>
        {toast&&<div className="reader-feedback" role="status" aria-live="polite"><CheckCheck size={16}/><span>{toast.text}</span></div>}
        <footer className="reader-footer"><button className={"read-button"+(read.includes(activePaper.id)?" done":"")} onClick={()=>toggleRead(activePaper.id)} aria-pressed={read.includes(activePaper.id)}>{read.includes(activePaper.id)?<CheckCheck size={17}/>:<Check size={17}/>}<span>{read.includes(activePaper.id)?"已读":"标为已读"}</span></button><div className="reader-navigation"><button className="reader-step" disabled={reader.index===0} onClick={()=>stepReader(-1)}>上一篇</button><button className="reader-step" disabled={reader.index===reader.papers.length-1} onClick={()=>stepReader(1)}>下一篇</button></div></footer>
      </div>}
    </dialog>

    <dialog ref={profileDialog} className="profile-modal" aria-labelledby="profile-title" onCancel={()=>setShowProfile(false)} onClose={()=>setShowProfile(false)} onClick={e=>{if(e.target===e.currentTarget)setShowProfile(false);}}><div className="profile-body">
      <div className="modal-head"><span className="section-kicker">RESEARCH PROFILE</span><button className="icon-button" autoFocus onClick={()=>setShowProfile(false)} aria-label="关闭研究画像"><X size={22}/></button></div><h2 id="profile-title">你的研究画像</h2><p className="profile-focus">{researchProfile.focus}</p>
      <p className="preference-help">点选希望优先阅读的方向。使用推荐排序时，所选方向会排在前面。偏好仅保存在本浏览器。</p>
      <div className="profile-topics">{topics.map(t=>{const Icon=topicIcons[t.id];return <button type="button" key={t.id} aria-pressed={preferred.includes(t.id)} onClick={()=>prefer(t.id)}>
        <Icon size={19}/><div><strong>{t.label}</strong><p>{t.description}</p></div>
        {preferred.includes(t.id)&&<Check size={16}/>}</button>;})}</div>
      <div className="profile-principles"><h3>选文与发表标记</h3>
        <p>每期最多收录 18 篇。优先考虑选样、标注成本与鲁棒训练方法，分数相近时兼顾不同方向。没有合适的新论文时会少推。</p>
        <p>CCF A 标记按第七版目录匹配。作者注明录用与已发表分开标注，点击标记可查看依据。未标注表示暂缺匹配证据。</p>
      </div><button className="primary-button" onClick={()=>setShowProfile(false)}>返回阅读</button>
    </div></dialog>
    <dialog ref={mobileDialog} className="mobile-navigation" aria-label="移动导航" onCancel={()=>setMobileNav(false)} onClose={()=>setMobileNav(false)} onClick={e=>{if(e.target===e.currentTarget)setMobileNav(false);}}><div className="mobile-navigation-inner">{navigationContent(true)}</div></dialog>
    {toast&&!reader&&<div className="toast" role="status" aria-live="polite"><CheckCheck size={17}/><span>{toast.text}</span></div>}
  </div>;
}
