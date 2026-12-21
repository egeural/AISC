import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ChevronDown, FileSearch, FolderOpen, Send, ShieldCheck } from 'lucide-react'
import { readSource, type Artifact, type Execution } from '../services/executions'
import type { Task } from '../services/tasks'

type Folder = {token:string, folder:string, files:{path:string, bytes:number}[], skipped:number}
type Preview = {digest:string, prompt:string}
type Report = {
  answer:string, paths:string[], changes:{kind:'added'|'removed'|'modified',path:string}[],
  reverted:string[], patch:string, omitted:boolean
}

async function request<T>(task:Task, token:string, action:string, body:object):Promise<T> {
  const response = await fetch('/api/v1/tasks/'+task.id+'/inspection/'+action, {
    method:'POST', headers:{'Content-Type':'application/json','X-AISC-CSRF':token},
    body:JSON.stringify({version:task.version,...body}), cache:'no-store',
    signal:AbortSignal.timeout(action==='folder' ? 255000 : 15000),
  }).catch(()=>null)
  if (!response) throw Error('Bağlantı kesildi. Tekrar denemeden önce görev geçmişini kontrol et.')
  if (!response.ok) {
    const detail = (await response.json()).detail
    throw Error(typeof detail==='string' ? detail : 'Dosya seçimini kontrol et.')
  }
  return response.json()
}

export default function Inspection({task,token,disabled}: {task:Task,token:string,disabled:boolean}) {
  const client = useQueryClient()
  const params = new URLSearchParams(window.location.search)
  const focus = params.get('task')===task.id ? params.get('inspect') : null
  const [open,setOpen] = useState(focus==='claude' || focus==='codex')
  const [provider,choose] = useState(focus==='codex' ? 'Codex' : 'Claude Code')
  const [paths,select] = useState<string[]>([])
  const [confirmed,confirm] = useState(false)
  const folder = useMutation({mutationFn:()=>request<Folder>(task,token,'folder',{}), retry:false})
  const selection = {provider,paths,token:folder.data?.token}
  const preview = useMutation({mutationFn:()=>request<Preview>(task,token,'preview',selection), retry:false})
  const send = useMutation({
    mutationFn:()=>request<Execution>(task,token,'send',{...selection,digest:preview.data?.digest,confirm:'SEND'}),
    retry:false,
    onSuccess: run => client.setQueryData<Execution[]>(['executions',task.id], old => [run,...(old??[]).filter(r=>r.id!==run.id)]),
    onSettled:()=>Promise.all([['tasks'],['workspace'],['executions',task.id]].map(queryKey=>client.invalidateQueries({queryKey}))),
  })
  function reset() {
    confirm(false)
    preview.reset()
    send.reset()
  }
  const busy = folder.isPending || preview.isPending || send.isPending
  const files = folder.data?.files ?? []
  const error = folder.error || preview.error || send.error
  return <section className="mt-4 rounded-xl border border-indigo-200 bg-indigo-50/50 p-4 text-sm">
    <button aria-expanded={open} className="w-full justify-between" onClick={()=>setOpen(!open)}>
      <span className="flex items-center gap-2"><FileSearch size={18}/> AISC’de incele · Claude Code / Codex</span>
      <ChevronDown size={18} className={open?'rotate-180':''}/>
    </button>
    {open && <fieldset disabled={disabled || busy} className="grid min-w-0 gap-4 mt-4">
      <p className="flex items-start gap-2"><ShieldCheck size={18} className="shrink-0 text-emerald-700"/>
        {task.employee_name} seçtiğin dosyaları salt okunur inceler. Yanıt ve oturum sırasında gözlenen değişiklikler bu görevde saklanır.</p>
      <div className="flex flex-wrap gap-2">
        {['Claude Code','Codex'].map(name=><button key={name} aria-pressed={provider===name}
          onClick={()=>{reset();choose(name)}}>{name}</button>)}
      </div>
      <div>
        <button onClick={()=>{reset();select([]);folder.mutate()}}><FolderOpen size={16}/>
          {folder.isPending?'Mac’te klasörü seç…':folder.data?'Klasörü değiştir':'Mac’ten klasör seç'}</button>
        <p className="mt-2 text-xs">AISC desteklenen kaynak dosyalarını yerelde tarar. Gizli dosyalar ve bağlantılar hariç. Yalnızca seçtiğin dosyaların içeriği onayından sonra gönderilir.</p>
      </div>
      {folder.data && <>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <b>{folder.data.folder} · {paths.length} / {files.length} seçili</b>
          {files.length<=100 && <button onClick={()=>{reset();select(paths.length===files.length?[]:files.map(file=>file.path))}}>
            {paths.length===files.length?'Seçimi temizle':'Tümünü seç'}</button>}
        </div>
        <div className="grid max-h-52 gap-1 overflow-auto">
          {files.map(file=><label key={file.path} className="team-choice bg-white">
            <input type="checkbox" checked={paths.includes(file.path)}
              onChange={e=>{reset(); select(e.target.checked?[...paths,file.path]:paths.filter(path=>path!==file.path))}}/>
            {file.path}<small className="ml-auto text-slate-500">{file.bytes} B</small>
          </label>)}
        </div>
        <p className="text-xs">En fazla 100 dosya ve 128 KiB toplam istek. Atlanan dosya sayısı {folder.data.skipped}. Gizli veya özel içerikleri seçme. Seçim 10 dakika geçerli.</p>
        {!preview.data && <button className="primary justify-self-start" disabled={!paths.length || paths.length>100}
          onClick={()=>preview.mutate()}>{preview.isPending?'Hazırlanıyor…':'Gönderimi önizle'}</button>}
      </>}
      {preview.data && <>
        <label>{provider} için tam istek
          <textarea rows={10} className="bg-white font-mono text-sm" value={preview.data.prompt} readOnly/>
        </label>
        <label className="team-choice bg-white">
          <input type="checkbox" checked={confirmed} onChange={e=>confirm(e.target.checked)}/>
          Bu isteğin {provider} hesabımla sağlayıcıya gönderilmesini onaylıyorum. Kullanım kotası veya ücret uygulanabilir.
        </label>
        <button className="primary justify-self-start" disabled={!confirmed} onClick={()=>{confirm(false);send.mutate()}}>
          <Send size={16}/>{send.isPending?'Başlatılıyor…':provider+' ile incelemeyi başlat'}</button>
        <button className="justify-self-start" onClick={reset}>Önizlemeyi kapat</button>
      </>}
      {error && <p role="alert">{error.message}</p>}
    </fieldset>}
  </section>
}

export function InspectionReport({file}:{file:Artifact}) {
  const source=useQuery({queryKey:['source',file.id],queryFn:()=>readSource(file.id),retry:false})
  if(source.isError) return <p role="alert">Rapor yüklenemedi. <button onClick={()=>void source.refetch()}>Tekrar dene</button></p>
  if(!source.data) return <p>Rapor yükleniyor…</p>
  const report:Report=JSON.parse(source.data)
  const labels={added:'Eklendi',modified:'Değişti',removed:'Kaldırıldı veya kapsam dışı'}
  return <section className="mt-4 rounded-xl border border-slate-200 bg-white p-4">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h3 className="m-0">Çalışanın yanıtı</h3>
      <a download="Report.json" href={'/api/v1/artifacts/'+file.id+'/content'}>Raporu indir</a>
    </div>
    <div className="my-4 whitespace-pre-wrap wrap-anywhere leading-6">{report.answer}</div>
    <details className="border-t border-slate-200 pt-3">
      <summary className="cursor-pointer">Paylaşılan dosyalar ({report.paths.length})</summary>
      {report.paths.map(path=><div className="mt-1 font-mono text-xs" key={path}>{path}</div>)}
    </details>
    <h3 className="text-base">Oturum sırasında değişen dosyalar</h3>
    <p className="mb-3">Salt okunur inceleme. Değişiklikleri kimin yaptığı belirlenemez.</p>
    {!report.changes.length && !report.reverted.length && <b>Desteklenen dosyalarda değişiklik gözlenmedi.</b>}
    {report.changes.map(change=><div className="flex flex-wrap gap-2 border-t border-slate-100 py-2" key={change.path}>
      <span className="font-semibold">{labels[change.kind]}</span><code>{change.path}</code></div>)}
    {report.reverted.map(path=><p key={path}>Değişip eski haline döndü · {path}</p>)}
    {report.omitted && <p>Satır farkları rapor boyutunu aşıyor.</p>}
    {report.patch && <details className="mt-3">
      <summary className="cursor-pointer text-indigo-700">Seçilen dosyaların satır farklarını göster</summary>
      <pre className="mt-2 max-h-80 overflow-auto rounded-lg bg-slate-950 p-4 text-xs leading-5 text-white">{report.patch}</pre>
    </details>}
  </section>
}
