import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { FolderOpen, Copy, Terminal } from 'lucide-react'
import { write } from '../services/workspace'
import type { Task } from '../services/tasks'
import type { Project } from '../services/projects'
import { directory } from '../services/employees'

type Manifest = {revision:number, files:{path:string,bytes:number}[], modified:number}
const endpoint = (id:string) => 'projects/'+id+'/files'
function useFiles(id:string, enabled:boolean) {
  return useQuery({queryKey:['files',id],enabled,retry:false,queryFn:async ():Promise<Manifest>=>{
    const res=await fetch('/api/v1/'+endpoint(id),{cache:'no-store'})
    if(!res.ok) throw Error('Project files unavailable.')
    return res.json()
  }})
}

export function allowedPath(path:string) {
  return path.length<=180 && /\.(js|jsx|ts|tsx|json|md|css|html|py|mjs|cjs)$/i.test(path)
    && path.split('/').every(part=>/^[a-z0-9_][a-z0-9_.-]*$/i.test(part) && !part.endsWith('.')
      && !/^(node_modules|vendor|dist|build|coverage|__pycache__|venv|target)$|secret|credential|password|private.key|token|auth.json|lock.json/i.test(part))
}

export function ProjectFiles({id,token}:{id:string,token:string}) {
  const [open,toggle]=useState(false)
  const [items,setItems]=useState<{path:string,file:File}[]>([])
  const [skipped,skip]=useState(0)
  const [chosen,choose]=useState<string[]>([])
  const [confirmed,confirm]=useState(false)
  const files=useFiles(id,open)
  const client=useQueryClient()
  const data=files.data
  const selected=items.filter(x=>chosen.includes(x.path))
  const bytes=selected.reduce((total,x)=>total+x.file.size,0)
  const save=useMutation({
    mutationFn:async()=>{
      const contents:Record<string,string>={}
      for(const {path,file} of selected) {
        const text=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(await file.arrayBuffer())
        if(text.includes('\0') || /-----BEGIN [\w ]*PRIVATE KEY|(?:sk-|gh[pousr]_|github_pat_|AKIA)[\w-]{12,}|(?:password|api[_-]?key|secret|access[_-]?token)["']?\s*[:=]\s*["'][^'"]{6,}/i.test(text))
          throw Error('Skipped import. Check '+path+' for binary content or credentials.')
        contents[path]=text
      }
      await write(endpoint(id),token,{files:contents,revision:data!.revision},'PUT')
    },
    onSuccess:async()=>{setItems([]);choose([]);skip(0);confirm(false)
      await client.invalidateQueries({queryKey:['files',id]})},
  })
  return <details className="mt-4 text-sm" onToggle={e=>toggle(e.currentTarget.open)}>
    <summary className="font-medium cursor-pointer">Local project files</summary>
    <div className="mt-3 grid gap-3 rounded-xl bg-slate-50 p-4">
      {files.isError && <p role="alert">Project files unavailable.</p>}
      {data && <>
        <div className="flex flex-wrap justify-between gap-3">
          <b>{data.files.length} files · Revision {data.revision}</b>
          {!!data.modified && <a href={'/api/v1/'+endpoint(id)+'/patch'} download="project.patch">Download approved patch ({data.modified} files)</a>}
        </div>
        {!!data.files.length && <details><summary className="cursor-pointer">Browse imported paths</summary>
          <pre className="max-h-48 overflow-auto text-xs mt-2">{data.files.map(x=>x.path).join('\n')}</pre>
        </details>}
        <p>Select a folder, then choose the files AISC can copy to local storage. Original files stay untouched. Exclude secrets and private data. Hidden paths, common dependencies, unsupported formats and files over 64 KiB are filtered.</p>
        <label className="cursor-pointer"><FolderOpen size={16} className="inline mr-2"/>Choose folder
          <input type="file" multiple ref={node=>{node?.setAttribute('webkitdirectory','')}} onChange={e=>{
            const all=Array.from(e.currentTarget.files??[])
            const candidates=all.map(file=>({file,path:file.webkitRelativePath.split('/').slice(1).join('/')}))
              .filter(x=>allowedPath(x.path) && x.file.size<=65536)
            setItems(candidates);skip(all.length-candidates.length);choose([]);confirm(false);save.reset()
            e.currentTarget.value=''
          }}/>
        </label>
        {!!skipped && <p>{skipped} files excluded</p>}
        {!!items.length && <>
          <div className="flex flex-wrap items-center gap-3">
            <button onClick={()=>choose(chosen.length===items.length?[]:items.map(x=>x.path))}>{chosen.length===items.length?'Clear selection':'Select eligible files'}</button>
            <span>{chosen.length} / 500 files · {Math.ceil(bytes/1024)} / 4096 KiB</span>
          </div>
          <div className="max-h-56 overflow-auto grid gap-1">{items.map(({path})=><label className="team-choice bg-white" key={path}>
            <input type="checkbox" checked={chosen.includes(path)} onChange={e=>choose(e.target.checked?[...chosen,path]:chosen.filter(p=>p!==path))}/>{path}
          </label>)}</div>
          {!!data.revision && <label className="team-choice"><input type="checkbox" checked={confirmed} onChange={e=>confirm(e.target.checked)}/>
            Replace the stored copy and reset the patch baseline. Download any approved changes first.</label>}
          <button className="primary justify-self-start" disabled={!bytes || chosen.length>500 || bytes>4194304 || (!!data.revision&&!confirmed) || save.isPending}
            onClick={()=>save.mutate()}>Import selected files</button>
        </>}
        {save.error && <p role="alert">{save.error.message}</p>}
        {save.isSuccess && <p role="status">Imported. Open a pending task and select Work on project files.</p>}
      </>}
    </div>
  </details>
}

export type Selection = {targets:string[], revision:number}
export function FileTask({task,project,start,disabled,retryBlocked,token}:{retryBlocked:boolean,token:string,task:Task,project?:Project,start:(s:Selection)=>void,disabled:boolean}) {
  const [open,toggle]=useState(false)
  const [chosen,choose]=useState<string[]>([])
  const [added,add]=useState('')
  const client=useQueryClient()
  const [provider,select]=useState('Codex')
  const [status,setStatus]=useState('')
  const data=useFiles(task.project_id,open)
  const team=useQuery({queryKey:['employees'],queryFn:directory,enabled:open,retry:false})
  const employee=team.data?.employees.find(e=>e.id===task.employee_id)
  const targets=[...chosen,...added.split('\n').map(s=>s.trim()).filter(Boolean)]
  const valid=!added.split('\n').some(line=>data.data?.files.some(f=>f.path.toLowerCase()===line.trim().toLowerCase())) && targets.length>0 && targets.length<=5 && new Set(targets.map(p=>p.toLowerCase())).size===targets.length && targets.every(allowedPath)
  const prompt=[
    'Project: '+task.project_name,project?.objective,
    'Employee: '+task.employee_name+' · '+(employee?.role??''),employee?.personality,employee?.instructions,
    'Task: '+task.title,task.description,'Acceptance criteria:',...task.acceptance_criteria.map(c=>'- '+c),
    targets.length?'Target files: '+targets.join(', '):'Identify the relevant files first.',
    'Review the project and propose a plan. Preserve existing edits. Ask before modifying files, running commands or contacting external services. Report changed files and tests.'
  ].filter(Boolean).join('\n')
  const launch=useMutation({
    mutationFn: async () => {
      const hash = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(prompt))
      const digest = Array.from(new Uint8Array(hash), b=>b.toString(16).padStart(2,'0')).join('')
      await write('tasks/'+task.id+'/terminal',token,{provider,targets,version:task.version,digest})
      return provider
    },
    onSettled: () => Promise.all([['terminal',task.id],['tasks']].map(queryKey=>client.invalidateQueries({queryKey}))),
  })
  return <details onToggle={e=>toggle(e.currentTarget.open)} className="mt-4 text-sm">
    <summary className="cursor-pointer font-medium text-indigo-700">Work on project files · Open Codex or Claude Code</summary>
    {open && <div className="mt-3 grid gap-3 bg-slate-50 p-4 rounded-xl">
      {data.isError && <p role="alert">Could not load project files.</p>}
      {data.data?.revision ? <>
        <p>Select up to five files for this attempt. Files larger than 4,000 bytes can provide context only. The employee may see snippets from other imported files.</p>
        <div className="grid max-h-56 overflow-auto gap-1">
          {data.data.files.map(file=><label key={file.path} className="team-choice bg-white">
            <input type="checkbox" disabled={file.bytes>4000} checked={chosen.includes(file.path)}
              onChange={e=>choose(e.target.checked?[...chosen,file.path]:chosen.filter(p=>p!==file.path))}/>
            {file.path} {file.bytes>4000 && '· context only'}
          </label>)}
        </div>
        <label>New file paths (one per line)<textarea rows={2} value={added} onChange={e=>add(e.target.value)} placeholder="src/utils.ts"/></label>
        {!!targets.length && !valid && <p role="alert">Choose up to five unique paths. Use checkboxes for existing files. New paths must be supported relative source files.</p>}
        <button className="primary justify-self-start" disabled={disabled||retryBlocked||!valid||!task.local_enabled}
          onClick={()=>start({targets,revision:data.data!.revision})}>Run on selected files</button>
      </> : <p>Import files under Projects → Local project files to run locally.</p>}
      <div className="mt-2 border-t border-slate-200 pt-4">
        <h3 className="simulation-title flex items-center gap-2"><Terminal size={17}/> Open in Terminal</h3>
        <p className="mt-2">Choose the real project folder in Finder. The CLI can access more than your imported files. Check the folder and prompt in Terminal, then type <b>SEND</b> within five minutes or press Return to cancel.</p>
      </div>
      <label>CLI for {task.employee_name}<select value={provider} disabled={launch.isPending} onChange={e=>{select(e.target.value);launch.reset();setStatus('')}}><option>Codex</option><option>Claude Code</option></select></label>
      <p>{provider==='Codex'?'Codex starts read-only.':'Claude Code starts in plan mode.'} Your CLI account and usage limits apply. Stop the session in Terminal. AISC emergency stop cannot end an external session.</p>
      {employee && project ? <><textarea aria-label="Prompt preview" rows={7} readOnly value={prompt}/>
        <div className="flex flex-wrap gap-2">
          <button className="primary" disabled={disabled || launch.isPending || (!!targets.length && !valid)}
            onClick={()=>{setStatus('');launch.mutate()}}>
            <Terminal size={16}/>{launch.isPending?'Opening Terminal…':'Open '+provider+' for approval'}
          </button>
        <button className="justify-self-start" onClick={async()=>{
          try {await navigator.clipboard.writeText(prompt);setStatus('Copied to clipboard.')}
          catch {setStatus('Select the preview and copy manually.')}
        }}><Copy size={15}/>Copy prompt</button>
        </div>
        {launch.isSuccess && <p role="status">Requested {launch.data} in Terminal. Check Terminal for approval or cancellation.</p>}
        {launch.error && <p role="alert">{launch.error.message}</p>}
        {status && <p role="status">{status}</p>}</> : <p>Loading employee details…</p>}
    </div>}
  </details>
}
