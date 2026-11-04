import React, { act } from 'react'
import { createRoot } from 'react-dom/client'
import { describe, expect, it, vi } from 'vitest'
import { AnswerText } from './components/AnswerText'
import type { Source } from './api'
;(globalThis as typeof globalThis & {IS_REACT_ACT_ENVIRONMENT:boolean}).IS_REACT_ACT_ENVIRONMENT=true

describe('safe answer rendering',()=>{
  it('formats actual text and valid citations while leaving HTML and out-of-range references inert',async()=>{
    const element=document.createElement('div'),root=createRoot(element),cite=vi.fn()
    const sources:Source[]=[{document:'tps.txt',page:null,section:'Paragraph 1',version:null,relevance:.6,excerpt:'Evidence'}]
    await act(async()=>root.render(<AnswerText text={'## Production principles\n- **Jidoka** uses evidence [S1].\n- `<img src=x onerror=alert(1)>` [S99]\n\nRead the source.'} sources={sources} onCitation={cite}/>))
    expect(element.querySelector('h4')?.textContent).toBe('Production principles')
    expect(element.querySelectorAll('li')).toHaveLength(2)
    expect(element.querySelector('strong')?.textContent).toBe('Jidoka')
    expect(element.querySelector('img')).toBeNull()
    expect(element.textContent).toContain('[S99]')
    expect(element.querySelectorAll('button')).toHaveLength(1)
    await act(async()=>element.querySelector('button')?.click())
    expect(cite).toHaveBeenCalledWith(0)
    await act(async()=>root.unmount())
  })
})
