import {Award, ExternalLink} from "lucide-react";
import type {Venue} from "./types";

export type VenueFilter = "any" | "a" | "published" | "accepted" | "verified";
export function verified(v:Venue) {
  return v.evidence==="publisher" || v.evidence==="dblp";
}
export function matchesVenue(v:Venue|undefined, filter:VenueFilter) {
  if(filter==="any")return true;
  if(!v || v.rank!=="CCF A")return false;
  if(filter==="verified")return verified(v) && v.status==="published";
  return filter==="a" || filter===v.status;
}
function venueStatus(v:Venue) {
  if(v.status==="accepted")return "作者注明录用";
  return verified(v)?"已核实发表":"作者注明发表";
}
function venueName(v:Venue) {
  return [v.name,v.year].filter(Boolean).join(" ");
}

export function VenueMark({venue:v}:{venue:Venue}) {
  return <a className={"venue-mark"+(verified(v)?" verified":"")} href={v.url}
    target="_blank" rel="noopener noreferrer" title={"查看依据 · "+venueStatus(v)}>
    <Award size={14}/><strong>{v.rank}</strong><span>{venueName(v)}</span>
    <span className="venue-status">{venueStatus(v)}</span><ExternalLink size={12}/>
  </a>;
}

export function VenueDetails({venue:v}:{venue:Venue}) {
  const evidence = {
    "arxiv-comment":"arXiv 作者备注",
    "arxiv-journal":"arXiv 出版信息",
    "dblp":"DBLP 书目记录",
    "publisher":"出版方记录",
  };
  return <section className="venue-details" aria-label="发表与录用依据">
    <VenueMark venue={v}/>
    <p>{verified(v)?"论文已匹配到正式出版记录。":v.status==="accepted"?
      "录用信息来自作者备注，尚未独立核实正式发表。":"作者提供了出版信息，尚未独立核实。"}
      分级采用 CCF 第七版目录。</p>
    <div className="source-links">
      <a href={v.url} target="_blank" rel="noopener noreferrer">{evidence[v.evidence]} <ExternalLink size={12}/></a>
      <a href={v.rankUrl} target="_blank" rel="noopener noreferrer">CCF 目录 <ExternalLink size={12}/></a>
    </div>
  </section>;
}
