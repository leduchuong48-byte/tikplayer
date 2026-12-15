from pathlib import Path
import hashlib,json
root=Path(__file__).resolve().parent
stage=root.parent/'release' if (root.parent/'release').is_dir() else root.parent
s=(root/'frontend/current-entry.js').read_text()
scheduler=(root/'frontend/schedule.mjs').read_text()
schedname='schedule-'+hashlib.sha256(scheduler.encode()).hexdigest()[:12]+'.mjs'
(stage/'web/assets'/schedname).write_text(scheduler)
s='import {prioritize,canCache,remember,pendingFor,finish} from "/assets/'+schedname+'";\n'+s
helper=(root/'frontend/operation-feedback.mjs').read_text();h=hashlib.sha256(helper.encode()).hexdigest()[:12]
helpername=f'operation-feedback-{h}.mjs';(stage/'web/assets'/helpername).write_text(helper)
s=f'import {{followOperation,retireMedia}} from "/assets/{helpername}";\n'+s

def replace(old,new):
 global s
 assert s.count(old)==1,(old[:120],s.count(old))
 s=s.replace(old,new)
replace('/* PLAYBACK_RUNTIME */',(root/'frontend/playback.js').read_text())
replace('let r=await e.post(`/v1/operations`,t);return', '''remember(t);let r=await e.post(`/v1/operations`,t);r=await followOperation(e,r,{onProgress:op=>{operationResult(op);document.dispatchEvent(new CustomEvent('operationprogress',{detail:op}))},onBackgroundResult:op=>{document.dispatchEvent(new Event('operationschanged'));if(op.status==='confirmed')document.dispatchEvent(new CustomEvent('operationconfirmed',{detail:op}));else document.dispatchEvent(new CustomEvent('appnotice',{detail:op.message||'操作失败，原媒体保留'}));}});return''')
# A lost POST response is followed by GET on the same ID; mutation is never repeated.
replace('throw e instanceof i&&e.status>=400&&e.status<500&&f(n),document.dispatchEvent(new Event(`operationschanged`)),e', '''if(e instanceof i&&e.status>=400&&e.status<500){operationResult({operationId:n,status:"failed"});f(n);document.dispatchEvent(new Event('operationschanged'));throw e;}return await followOperation(arguments[0],{...arguments[1],status:'unknown',message:'连接暂时中断，正在核实结果…'},{onProgress:op=>{operationResult(op);document.dispatchEvent(new CustomEvent('operationprogress',{detail:op}))},onBackgroundResult:op=>{document.dispatchEvent(new Event('operationschanged'));if(op.status==='confirmed')document.dispatchEvent(new CustomEvent('operationconfirmed',{detail:op}));else document.dispatchEvent(new CustomEvent('appnotice',{detail:op.message||'操作失败，原媒体保留'}));}})''')
replace('confirmed:e=>{e.destination&&jt(e.destination.directory,e.destination.sourceKey),document.dispatchEvent(new CustomEvent(`operationconfirmed`,{detail:e}))}', 'confirmed:e=>{document.dispatchEvent(new CustomEvent(`operationconfirmed`,{detail:e}))}')
old='''document.addEventListener(`operationconfirmed`,e=>{let t=e.detail,n=A.videoStack[A.currentIndex];t.status===`confirmed`&&n?.source===t.origin.sourceKey&&n?.raw_path===t.origin.path&&W(!0),(A.currentTab===`files`||vn())&&J(A.currentSource,A.currentPath,{refresh:!0})})'''
handler='''function feedbackConfirmed(e){
 const op=e.detail;
 if(op.status!=='confirmed'||feedbackHandled.has(op.operationId))return;
 feedbackHandled.add(op.operationId);
 if(feedbackHandled.size>1000)feedbackHandled.delete(feedbackHandled.values().next().value);
 if(D?.draft?.operationId===op.operationId)D.close();
 if(op.destination)void jt(op.destination.directory,op.destination.sourceKey);
 Q(op.kind==='delete'?'已删除':'已移动');
 const advance=retireMedia(A,op.origin);
 if(advance)void W(true);
 if(A.currentTab==='files'||vn())void J(A.currentSource,A.currentPath,{refresh:true});
}'''
replace(old,"document.addEventListener('operationconfirmed',feedbackConfirmed)")
s+='\nconst feedbackHandled=new Set();\n'+handler+'''\ndocument.addEventListener('operationprogress',e=>{
 const op=e.detail;
 if(op.status==='confirmed'||op.status==='failed'||op.status==='blocked')return;
 const message=op.status==='unknown'?'连接暂时中断，正在核实结果…':op.kind==='delete'?'正在删除…':'正在移动，完成后自动播放下一项…';
 if(D?.draft?.operationId===op.operationId)D.status(message);
});\n'''
replace('Q(r.status===`confirmed`?`文件已删除`:`已加入任务，请查看结果`)', "Q(r.status==='confirmed'?'已删除':r.status==='failed'||r.status==='blocked'?(r.message||'删除失败，原媒体保留'):'正在删除，完成后自动播放下一项…')")
replace('wn.add(n);try{',"wn.add(n);Q('正在删除…');try{")
# Immediate success is handled by existing callers; slow success by followOperation callback.
replace('this.status(`正在提交，请勿重复操作…`)',"this.status('正在移动…')")
replace('this.status(t.message||`已提交，状态保留在任务区`)',"this.status(t.status==='failed'||t.status==='blocked'?(t.message||'移动失败，原媒体保留'):t.status==='confirmed'?'已移动':'正在移动，完成后自动播放下一项…')")
# Faster task list refresh provides recovery feedback for operations started before reload.
replace('a=setTimeout(c,3e4)', 'a=setTimeout(c,1500)')
# Folder playback should include images as well as videos, and recognize image extensions (including .bmp) even if /v1/browse tagged them as video.
replace('i=e?.type||(un(n)?`image`:`video`)', 'i=e?.type===`image`||un(e?.name||n)?`image`:e?.type||`video`')
replace('function gn(){if(!A.currentFileList)return;let e=A.currentFileList.filter(e=>dn(e)).map(e=>pn({...e,type:`video`},e.path));if(e.length===0)return Q(`无视频`);De(),G(),A.playMode=`folder`,A.videoStack=e,A.currentIndex=0,N(),U(`play`),K(e[0]),Q(`播放 ${e.length} 个视频`)}', 'function gn(){if(!A.currentFileList)return;let e=A.currentFileList.filter(e=>!e.is_dir&&(e.type===`image`||un(e.name||e.path)||dn(e))).map(e=>pn(e,e.path));if(e.length===0)return Q(`当前目录无可播放媒体`);let t=e.filter(e=>e.type===`image`).length,n=e.length-t,r=t===0?`播放 ${n} 个视频`:n===0?`播放 ${t} 张图片`:`播放 ${e.length} 项（${n} 视频 / ${t} 图片）`;De(),G(),A.playMode=`folder`,A.videoStack=e,A.currentIndex=0,N(),U(`play`),K(e[0]),Q(r)}')
# A leaf directory is already an unambiguous destination; keep the move confirmation.
replace('if(!t.current())return;n.replaceChildren();let i=document.createElement(`button`);i.type=`button`,i.className=`slot-btn selected`,i.textContent=`选择当前目录`', 'if(!t.current())return;n.replaceChildren();if(!r.some(item=>item.is_dir)){n.textContent=`已选定当前目录`;await this.select(e);return;}let i=document.createElement(`button`);i.type=`button`,i.className=`slot-btn selected`,i.textContent=`选择当前目录`')
name='index-feedback-'+hashlib.sha256(s.encode()).hexdigest()[:12]+'.js'
(stage/'web/assets'/name).write_text(s)
index=(root/'frontend/current-index.html').read_text().replace('index-CRAS2eBk.js',name);(stage/'web/index.html').write_text(index)
# Keep compatibility page but share its operation-result feedback through existing bundle entry.
compat=(root/'frontend/current-compat.html').read_text().replace('index-CRAS2eBk.js',name);(stage/'index.html').write_text(compat)
sw=(root/'frontend/current-sw.js').read_text().replace('frontend-upgrade-20261028.2','playback-20261212.1').replace('/assets/index-CRAS2eBk.js',f'/assets/{name}')
sw=sw.replace('/static/hls.min.js?v=3.0','/static/hls-1.7.5.min.js')
sw=sw.replace(f'"/assets/{name}",',f'"/assets/{name}",\n  "/assets/{helpername}",\n  "/assets/{schedname}",');(stage/'sw.js').write_text(sw)
manifest=json.loads((stage/'web/.vite/manifest.json').read_text());manifest['index.html']['file']='assets/'+name;(stage/'web/.vite/manifest.json').write_text(json.dumps(manifest,indent=2))
(stage/'web/build.json').write_text(json.dumps({'version':'3.0','buildId':'playback-20261212.1','assets':[name,helpername,schedname]},indent=2))
(root/'handler.js').write_text(handler)
print(name,helpername)
