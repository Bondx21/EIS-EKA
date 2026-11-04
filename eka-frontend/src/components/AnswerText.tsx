import type { ReactNode } from 'react'
import type { Source } from '../api'
import { splitCitations } from '../citations'

/** Small, text-only Markdown renderer. HTML and arbitrary links are never executed. */
export function AnswerText({text,sources,onCitation}: {text:string;sources?:Source[];onCitation:(index:number)=>void}) {
  const inline = (value:string): ReactNode[] => splitCitations(value,sources).map((part,index)=>{
    if ('cite' in part) return <button className="citation-link" key={index} aria-label={`View source ${part.cite}`} onClick={()=>onCitation(part.index)}>[{part.cite}]</button>
    return <span key={index}>{part.text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g).map((piece,pieceIndex)=>piece.startsWith('**')&&piece.endsWith('**') ? <strong key={pieceIndex}>{piece.slice(2,-2)}</strong> : piece.startsWith('`')&&piece.endsWith('`') ? <code key={pieceIndex}>{piece.slice(1,-1)}</code> : piece)}</span>
  })
  const blocks: ReactNode[] = []
  let paragraph:string[] = []
  let items:string[] = []
  let listType:'ul'|'ol'|null = null
  const flushParagraph = () => {if(paragraph.length){blocks.push(<p key={blocks.length}>{inline(paragraph.join('\n'))}</p>);paragraph=[]}}
  const flushList = () => {if(items.length){const content=items.map((item,index)=><li key={index}>{inline(item)}</li>);blocks.push(listType==='ol'?<ol key={blocks.length}>{content}</ol>:<ul key={blocks.length}>{content}</ul>);items=[];listType=null}}
  for(const line of text.split('\n')) {
    const heading=line.match(/^#{1,3}\s+(.+)$/)
    const bullet=line.match(/^\s*[-*]\s+(.+)$/)
    const numbered=line.match(/^\s*\d+[.)]\s+(.+)$/)
    if(heading){flushParagraph();flushList();blocks.push(<h4 key={blocks.length}>{inline(heading[1])}</h4>)}
    else if(bullet||numbered){flushParagraph();const type=numbered?'ol':'ul';if(listType&&listType!==type)flushList();listType=type;items.push((numbered||bullet)![1])}
    else if(!line.trim()){flushParagraph();flushList()}
    else{flushList();paragraph.push(line)}
  }
  flushParagraph();flushList()
  return <>{blocks}</>
}
