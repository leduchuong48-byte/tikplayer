import {followOperation,retireMedia} from "/assets/operation-feedback-0b501b1bd2ed.mjs";
import {prioritize,canCache,remember,pendingFor,finish} from "/assets/schedule-68fa670ffe0c.mjs";
var e=(e,t)=>()=>(t||(e((t={exports:{}}).exports,t,t.exports),e=null),t.exports);(function(){let e=document.createElement(`link`).relList;if(e&&e.supports&&e.supports(`modulepreload`))return;for(let e of document.querySelectorAll(`link[rel="modulepreload"]`))n(e);new MutationObserver(e=>{for(let t of e)if(t.type===`childList`)for(let e of t.addedNodes)e.tagName===`LINK`&&e.rel===`modulepreload`&&n(e)}).observe(document,{childList:!0,subtree:!0});function t(e){let t={};return e.integrity&&(t.integrity=e.integrity),e.referrerPolicy&&(t.referrerPolicy=e.referrerPolicy),t.credentials=e.crossOrigin===`use-credentials`?`include`:e.crossOrigin===`anonymous`?`omit`:`same-origin`,t}function n(e){if(e.ep)return;e.ep=!0;let n=t(e);fetch(e.href,n)}})();function t(e=globalThis.crypto){if(typeof e.randomUUID==`function`)return e.randomUUID();let t=e.getRandomValues(new Uint8Array(16));t[6]=t[6]&15|64,t[8]=t[8]&63|128;let n=Array.from(t,e=>e.toString(16).padStart(2,`0`)).join(``);return`${n.slice(0,8)}-${n.slice(8,12)}-${n.slice(12,16)}-${n.slice(16,20)}-${n.slice(20)}`}var n=e(((e,t,n)=>{(function(e,n){let r=n();typeof t==`object`&&t.exports&&(t.exports=r),e&&typeof e==`object`&&(e.PlaybackPolicy=r)})(typeof globalThis<`u`?globalThis:n,function(){let e=`direct_play_fail_cache_v2`,t=18e5;function n(e){return e&&typeof e==`object`?e:{}}function r(e){return`${String(e?.source||``)}::${String(e?.raw_path||``)}`}function i(e){let t=String(e||``).trim();if(!t)return``;let n=t.split(`/`).filter(Boolean);return n.length?n[n.length-1]:``}function a(e){return(typeof e?.name==`string`?e.name.trim():``)||i(e?.raw_path)}function o(e){return!e||e.type===`image`?!1:a(e)!==``}function s(e){if(!e||e.is_dir)return!1;if(e.type===`video`)return!0;if(e.type===`image`)return!1;let t=String(e.name||e.path||``).toLowerCase();return/\.(mp4|mkv|mov|avi|flv|webm|m3u8|ts|wmv|m2ts)(\?|$)/i.test(t)}function c(e){return String(e||`direct`)===`direct`?{method:`GET`,headers:{Range:`bytes=0-0`}}:{method:`HEAD`,headers:{}}}function l(e){return new Set([`link_generation_failed`,`auth_failed`,`upstream_unavailable`,`not_found`,`source_not_found`]).has(String(e||``))}function u(e,t){let n=new Set;return e.filter(e=>n.has(e)||t[e]!==!0?!1:(n.add(e),!0))}function d(e={}){let t={direct:e.hasDirectUrl!==!1,hls:e.hasHlsUrl===!0,transcode:e.hasTranscodeUrl===!0},n=e.manualTranscodeEnabled===!0,r=e.hasDirectFailCache===!0,i=e.directSafe!==!1,a=!i||e.recommendTranscode===!0;return u(n?i?[`transcode`,`hls`,`direct`]:[`transcode`,`hls`]:r||!i?[`hls`,`transcode`]:a?[`hls`,`transcode`,`direct`]:[`direct`,`hls`,`transcode`],t)}function f(e,t){let n=t instanceof Set?t:new Set(Array.isArray(t)?t:[]);return(Array.isArray(e)?e:[]).find(e=>!n.has(e))||``}function p(e={}){let t=String(e.type||``),n=Number(e.mediaRecoveries||0);return t===`mediaError`&&n<1?{action:`recover_media`,reason:`hls_fatal_media`}:t===`mediaError`?{action:`next_route`,reason:`hls_media_recovery_exhausted`}:t===`networkError`?{action:`next_route`,reason:`hls_fatal_network`}:{action:`next_route`,reason:`hls_fatal_other`}}function m(e={}){if(e.paused===!0||e.ended===!0||e.seeking===!0||Number(e.readyState||0)>=3)return!1;let t=Number(e.now||0),n=Number(e.stalledAt||0),r=Number(e.lastProgressAt||0),i=Math.max(1e3,Number(e.timeoutMs||8e3));return!n||t-n<i?!1:!r||t-r>=i}function h(e={}){if(String(e.route||``)!==`direct`||e.paused===!0||e.ended===!0||e.seeking===!0)return!1;let t=Number(e.now||0),n=Number(e.playbackStartedAt||0),r=Number(e.lastFrameAt||0),i=Math.max(1e3,Number(e.timeoutMs||8e3));return!n||t-n<i||Number(e.currentTime||0)<=0||e.frameCallbackSupported!==!0&&Number(e.videoWidth||0)>0&&Number(e.videoHeight||0)>0?!1:!r||t-r>=i}function g(e,t,i=Date.now()){if(!t)return!1;let a=n(e)[r(t)];return!a||!a.until?!1:i<Number(a.until)}function _(e,i,a=Date.now(),o=t){let s=Object.fromEntries(Object.entries(n(e)).filter(([,e])=>e&&Number(e.until)>a).sort(([,e],[,t])=>Number(t.ts||0)-Number(e.ts||0)).slice(0,255)),c=r(i);return{...s,[c]:{until:a+o,ts:a}}}function v(t){if(!t||typeof t.getItem!=`function`)return{};try{let r=t.getItem(e)||`{}`;return n(JSON.parse(r))}catch{return{}}}function y(t,r){if(t&&typeof t.setItem==`function`)try{t.setItem(e,JSON.stringify(n(r)))}catch{}}function b(e,t,n=Date.now()){return g(v(e),t,n)}function ee(e,n,r=Date.now(),i=t){let a=_(v(e),n,r,i);return y(e,a),a}return{DIRECT_FAIL_CACHE_KEY:e,DIRECT_FAIL_TTL_MS:t,buildPlaybackRoutePlan:d,classifyHlsFatalError:p,getPlaybackProbeRequest:c,getDisplayMediaName:a,isTerminalPlaybackError:l,isPlayableVideoItem:s,markDirectFailInStorage:ee,markDirectFailRecord:_,mediaFailKey:r,readDirectFailCache:v,nextUnattemptedPlaybackRoute:f,shouldTriggerNoFrameWatchdog:h,shouldTriggerPlaybackWatchdog:m,shouldShowMediaName:o,shouldUseDirectFailCache:g,shouldUseDirectFailCacheFromStorage:b,writeDirectFailCache:y}})})),r=e(((e,t,n)=>{(function(e,n){let r=n();typeof t==`object`&&t.exports&&(t.exports=r),e&&typeof e==`object`&&(e.UiPolicy=r)})(typeof globalThis<`u`?globalThis:n,function(){function e(e,t,n=100){let r=Math.max(0,Number(e||0)),i=Math.max(1,Number(n||100)),a=Math.max(0,Number(t||0));return Math.min(a,r+i)}function t(e){return String(e||``)===`group`?`i-folder-open`:`i-folder`}return{FILE_RENDER_BATCH_SIZE:100,folderIconId:t,nextRenderLimit:e}})}));n(),r();var i=class extends Error{code;status;constructor(e,t=`request_failed`,n=0){super(e),this.name=`ApiError`,this.code=t,this.status=n}};function a(e,t,n){return`${e}?${new URLSearchParams({source:t,path:n})}`}var o=class{transport;constructor(e=(...e)=>globalThis.fetch(...e)){this.transport=e}async request(e,t={},n=3e4){let r=new AbortController,a=()=>r.abort(t.signal?.reason);t.signal?.addEventListener(`abort`,a,{once:!0}),t.signal?.aborted&&a();let o=setTimeout(()=>r.abort(new DOMException(`读取超时，请重试`,`TimeoutError`)),n);try{let n=await this.transport(e,{...t,signal:r.signal,cache:`no-store`}),a=await n.json().catch(()=>{throw new i(`服务器返回了无效数据`,`invalid_response`,n.status)});if(!n.ok){let e=a?.error??a?.detail??a;throw new i(typeof e==`string`?e:e?.message||`请求失败（${n.status}）`,e?.code||e?.errorCode||`http_error`,n.status)}if(a&&typeof a==`object`&&!Array.isArray(a)&&typeof a.code==`number`&&a.code!==200)throw new i(a.message||`上游读取失败`,`upstream_error`);return a}finally{clearTimeout(o),t.signal?.removeEventListener(`abort`,a)}}post(e,t,n){return this.request(e,{method:`POST`,headers:{"Content-Type":`application/json`},body:JSON.stringify(t),signal:n})}};function s(e){if(!Array.isArray(e))throw new i(`目录数据格式不正确`,`invalid_directory`);return e}var c=class{generation=0;controller;begin(){this.controller?.abort(),this.controller=new AbortController;let e=++this.generation;return{signal:this.controller.signal,current:()=>e===this.generation&&!this.controller?.signal.aborted}}cancel(){this.generation++,this.controller?.abort()}},l=class{snapshots=new Map;api;constructor(e){this.api=e}async read(e){let t=await this.api.request(`/v1/config/${e}`);if(!Array.isArray(t.items)||typeof t.revision!=`string`)throw Error(`配置数据格式不正确`);return this.snapshots.set(e,t),t}async mutateFolder(e,n,r){let i=this.snapshots.get(`folders`);if(!i)throw Error(`请先重新读取收纳配置`);let a=i.items.map(e=>({...e}));if(n===`POST`)a.push({...r,id:r?.id||t()});else{let t=a.findIndex(t=>t.id===e);if(t<0)throw Error(`配置已变化，请重新读取`);n===`DELETE`?a.splice(t,1):a[t]={...a[t],...r,id:e}}let o=await this.api.request(`/v1/config/folders`,{method:`PUT`,headers:{"Content-Type":`application/json`},body:JSON.stringify({revision:i.revision,items:a})});return this.snapshots.set(`folders`,o),{status:`success`,items:o.items,revision:o.revision}}async mutateSource(e,t,n){let r=this.snapshots.get(`sources`);if(!r)throw Error(`请先重新读取来源配置`);let i=r.items.map(e=>({...e})),a=String(n?.existing_name||e||n?.name||``);if(t===`DELETE`)i=i.filter(t=>t.name!==e);else{let e=i.findIndex(e=>e.name===a);if(e>=0){if(n?.name!==i[e].name)throw Error(`现有来源不能直接改名`);i[e]={...i[e],...n,sourceKey:i[e].name}}else i.push({...n,sourceKey:n?.name})}let o=await this.api.request(`/v1/config/sources`,{method:`PUT`,headers:{"Content-Type":`application/json`},body:JSON.stringify({revision:r.revision,items:i})});return this.snapshots.set(`sources`,o),{status:`success`,items:o.items,revision:o.revision}}async fetch(e,t={}){let n=String(e),r=t.method||`GET`;try{if((n===`/v1/folders`||n===`/v1/sources`)&&r===`GET`){let e=await this.read(n.endsWith(`folders`)?`folders`:`sources`);return Response.json(e.items)}if((n===`/v1/folders/item`||/^\/v1\/folders\/[^/]+$/.test(n))&&r!==`GET`){let e=n===`/v1/folders/item`?void 0:decodeURIComponent(n.split(`/`).at(-1)),i=t.body?JSON.parse(String(t.body)):void 0;return Response.json(await this.mutateFolder(e,r,i))}if((n===`/v1/sources`||/^\/v1\/sources\/[^/]+$/.test(n))&&r!==`GET`){let e=n===`/v1/sources`?void 0:decodeURIComponent(n.split(`/`).at(-1));return Response.json(await this.mutateSource(e,r,t.body?JSON.parse(String(t.body)):void 0))}let i=new Headers(t.headers);if(n.startsWith(`/v1/folders`)&&r!==`GET`){let e=this.snapshots.get(`folders`)?.revision;e&&i.set(`If-Match`,e)}return await globalThis.fetch(e,{...t,headers:i})}catch(e){return(n.startsWith(`/v1/folders`)||n.startsWith(`/v1/sources`))&&document.dispatchEvent(new CustomEvent(`configerror`,{detail:{kind:n.includes(`sources`)?`sources`:`folders`,message:e.message}})),Response.json({detail:e.message},{status:409})}}},u=`tikplayer_pending_operations_v1`;function d(){try{let e=JSON.parse(localStorage.getItem(u)||`[]`);return Array.isArray(e)?e.filter(e=>e&&typeof e.operationId==`string`):[]}catch{return[]}}function f(e){try{localStorage.setItem(u,JSON.stringify(d().filter(t=>t.operationId!==e)))}catch{}}async function p(e,t){let n=String(t.operationId);try{let e=d().filter(e=>e.operationId!==n);e.push({...t,status:`unknown`,message:`提交结果待核实`}),localStorage.setItem(u,JSON.stringify(e.slice(-100)))}catch{}try{remember(t);let r=await e.post(`/v1/operations`,t);r=await followOperation(e,r,{onProgress:op=>{operationResult(op);document.dispatchEvent(new CustomEvent('operationprogress',{detail:op}))},onBackgroundResult:op=>{document.dispatchEvent(new Event('operationschanged'));if(op.status==='confirmed')document.dispatchEvent(new CustomEvent('operationconfirmed',{detail:op}));else document.dispatchEvent(new CustomEvent('appnotice',{detail:op.message||'操作失败，原媒体保留'}));}});return[`confirmed`,`failed`,`blocked`].includes(r.status)&&f(n),document.dispatchEvent(new Event(`operationschanged`)),r}catch(e){if(e instanceof i&&e.status>=400&&e.status<500){operationResult({operationId:n,status:"failed"});f(n);document.dispatchEvent(new Event('operationschanged'));throw e;}return await followOperation(arguments[0],{...arguments[1],status:'unknown',message:'连接暂时中断，正在核实结果…'},{onProgress:op=>{operationResult(op);document.dispatchEvent(new CustomEvent('operationprogress',{detail:op}))},onBackgroundResult:op=>{document.dispatchEvent(new Event('operationschanged'));if(op.status==='confirmed')document.dispatchEvent(new CustomEvent('operationconfirmed',{detail:op}));else document.dispatchEvent(new CustomEvent('appnotice',{detail:op.message||'操作失败，原媒体保留'}));}})}}function m(e,t){if(!e.source||!e.raw_path)throw Error(`请先选择媒体`);return{operationId:t,kind:`move`,origin:Object.freeze({sourceKey:e.source,path:e.raw_path}),status:`selecting`}}function h(e,t){if(!t.sourceKey||!t.directory)throw Error(`请重新选择目标来源与目录`);if([`submitting`,`prepared`,`running`,`verifying`,`pending`,`unknown`].includes(e.status))throw Error(`操作已提交，请查看任务状态`);return{...e,destination:Object.freeze({...t}),configRevision:void 0,status:`checking`}}function g(e){if(!e.destination)throw Error(`请选择收纳目标`);return{operationId:e.operationId,kind:e.kind,origin:e.origin,destination:e.destination,configRevision:e.configRevision}}var _=[],v=`button:not([disabled]),input:not([disabled]),select:not([disabled]),textarea:not([disabled]),[href],[tabindex="0"]`;function y(e,t){if(_.some(t=>t.element===e))return;let n=document.activeElement instanceof HTMLElement?document.activeElement:null;e.setAttribute(`role`,`dialog`),e.setAttribute(`aria-modal`,`true`),e.setAttribute(`aria-label`,t),e.tabIndex=-1;let r=t=>{if(_.at(-1)?.element!==e)return;if(t.key===`Escape`){t.preventDefault(),e.dispatchEvent(new CustomEvent(`dialogcancel`));return}if(t.key!==`Tab`)return;let n=[...e.querySelectorAll(v)].filter(e=>e.getClientRects().length>0),r=n[0]||e,i=n.at(-1)||e;!e.contains(document.activeElement)||!t.shiftKey&&document.activeElement===i?(t.preventDefault(),r.focus()):t.shiftKey&&document.activeElement===r&&(t.preventDefault(),i.focus())};document.addEventListener(`keydown`,r,!0),_.push({element:e,trigger:n,cleanup:()=>document.removeEventListener(`keydown`,r,!0)}),requestAnimationFrame(()=>{(e.querySelector(v)||e).focus()})}function b(e){let t=_.findIndex(t=>t.element===e);if(t<0)return;let[n]=_.splice(t,1);n.cleanup(),e.removeAttribute(`aria-modal`),n.trigger?.focus()}function ee(){return _.length>0}function te(e){return ee()||e instanceof Element&&!!e.closest(`input,textarea,select,button,[contenteditable="true"],[role="dialog"]`)}var ne=class{api;bindings;draft;requests=new c;resume;folder;dirty=!1;constructor(e,t){this.api=e,this.bindings=t,this.drawer.addEventListener(`dialogcancel`,()=>this.close()),document.getElementById(`archiveConfirm`).addEventListener(`click`,()=>void this.submit()),document.getElementById(`archiveRoot`).addEventListener(`click`,()=>void this.showRoot())}get drawer(){return document.getElementById(`archiveDrawer`)}status(e){document.getElementById(`archiveStatus`).textContent=e}summary(){let e=this.draft;if(!e)return;let t=e.origin.path.split(`/`).pop()||e.origin.path;document.getElementById(`archiveOrigin`).textContent=t,document.getElementById(`archiveOriginPath`).textContent=`${e.origin.sourceKey} · ${e.origin.path}`;let n=e.destination,r=n&&this.bindings.folders().find(e=>e.source===n.sourceKey&&e.path===n.directory);document.getElementById(`archiveDestination`).textContent=n?`${r?.name||n.directory.split(`/`).pop()||n.directory} · ${n.sourceKey}`:`请选择目标`,document.getElementById(`archiveDestinationPath`).textContent=n?`${n.sourceKey} · ${n.directory}`:``;let i=document.getElementById(`archiveConfirm`);i.disabled=e.status!==`ready`}open(e){this.draft&&[`submitting`,`pending`,`unknown`].includes(this.draft.status)&&this.bindings.notify(`上次操作状态保留在任务区`),this.requests.cancel(),this.resume?.(),this.draft=m(e??this.bindings.origin()??{},t()),this.resume=this.bindings.pause(),this.dirty=!1,this.folder=void 0,this.drawer.classList.add(`open`),document.getElementById(`archiveBackdrop`).classList.add(`open`),y(this.drawer,`收纳当前媒体`),this.summary(),this.status(``),this.showRoot()}close(){this.requests.cancel(),resetArchiveSearch(),this.drawer.classList.remove(`open`),document.getElementById(`archiveBackdrop`).classList.remove(`open`),b(this.drawer),this.resume?.(),this.resume=void 0,this.draft=void 0,this.folder=void 0,this.dirty=!1}get busy(){return this.dirty}async showRoot(){this.requests.cancel(),resetArchiveSearch(),this.folder=void 0,document.getElementById(`drawerTitle`).textContent=`收纳目标`,document.getElementById(`archiveRoot`).hidden=!0;let e=document.getElementById(`archiveSlots`);e.replaceChildren();let t=this.bindings.folders().filter(e=>e.enabled!==!1);if(!t.length)e.textContent=`尚未配置收纳目标，请到“收纳”添加`,document.getElementById(`archiveSearchCount`).textContent=`共 0 项`;else{for(let n of t){let t=document.createElement(`button`);t.type=`button`,t.className=`slot-btn`;let r=document.createElement(`span`);r.className=`slot-name`,r.textContent=n.name;let i=document.createElement(`small`);i.textContent=n.source||`未指定来源`,t.append(r,i),t.dataset.name=encodeURIComponent(n.name),t.dataset.path=encodeURIComponent(n.path),t.title=`${n.name} · ${n.source||`未指定来源`} · ${n.path}`,t.disabled=!n.source;let a=this.draft?.destination,o=a?.sourceKey===n.source&&a?.directory===n.path;o&&t.classList.add(`selected`),t.setAttribute(`aria-pressed`,String(o)),t.addEventListener(`click`,()=>n.type===`group`?void this.browse({sourceKey:n.source,directory:n.path}):void this.select({sourceKey:n.source,directory:n.path})),e.append(t)}kt()}}async browse(e){let t=this.requests.begin();resetArchiveSearch();this.folder=e,document.getElementById(`archiveRoot`).hidden=!1,document.getElementById(`drawerTitle`).textContent=`${e.sourceKey} · ${e.directory}`;let n=document.getElementById(`archiveSlots`);n.textContent=`读取目标目录…`;kt();try{let r=s(await this.api.request(a(`/v1/browse`,e.sourceKey,e.directory)+`&unfiltered=true&refresh=true`,{signal:t.signal}));if(!t.current())return;n.replaceChildren();if(!r.some(item=>item.is_dir)){n.textContent=`已选定当前目录`;await this.select(e);return;}let i=document.createElement(`button`);i.type=`button`,i.className=`slot-btn selected`,i.textContent=`选择当前目录`,i.addEventListener(`click`,()=>void this.select(e)),n.append(i);for(let t of r.filter(e=>e.is_dir)){let r=document.createElement(`button`);r.type=`button`,r.className=`slot-btn`,r.textContent=t.name,r.dataset.name=encodeURIComponent(t.name),r.dataset.path=encodeURIComponent(t.path),r.addEventListener(`click`,()=>void this.browse({sourceKey:e.sourceKey,directory:t.path})),n.append(r)}kt()}catch(r){if(!t.current())return;n.textContent=`目标目录读取失败：${r.message}`;let i=document.createElement(`button`);i.type=`button`,i.textContent=`重试`,i.addEventListener(`click`,()=>void this.browse(e)),n.append(i)}}async select(e){if(!this.draft)return;resetArchiveSearch();kt();let t=this.requests.begin();try{this.draft=h(this.draft,e),this.summary(),this.status(`正在检查目标…`),document.querySelectorAll(`#archiveSlots .slot-btn`).forEach(t=>{let n=decodeURIComponent(t.dataset.path||``)===e.directory;t.classList.toggle(`selected`,n),t.setAttribute(`aria-pressed`,String(n))});let n=await this.api.post(`/v1/operations/prepare`,g(this.draft),t.signal);if(!t.current()||!this.draft)return;this.draft={...this.draft,configRevision:n.configRevision,status:n.allowed?`ready`:`blocked`},this.status(n.message||(n.allowed?`可移动，确认后执行`:`此目标暂不支持移动`)),this.summary()}catch(e){if(!t.current()||!this.draft)return;this.draft.status=`blocked`,this.status(e.message),this.summary()}}async submit(){let e=this.draft;if(e&&e.status===`ready`){e.status=`submitting`,this.dirty=!0,this.summary(),this.status('正在移动…');try{let t=await p(this.api,g(e));this.draft===e&&(e.status=t.status,this.summary(),this.status(t.status==='failed'||t.status==='blocked'?(t.message||'移动失败，原媒体保留'):t.status==='confirmed'?'已移动':'正在移动，完成后自动播放下一项…')),document.dispatchEvent(new Event(`operationschanged`)),t.status===`confirmed`&&this.bindings.confirmed(t)}catch(t){this.draft===e&&(e.status=t instanceof i&&t.status>=400&&t.status<500?`failed`:`unknown`,this.status(e.status===`failed`?t.message:`提交结果待核实，请在任务区查询；不会自动重复移动`),this.summary()),document.dispatchEvent(new Event(`operationschanged`))}finally{this.dirty=!1}}}};function re(e,t,n,r=64,i=8){let a=Math.max(0,Math.floor(Math.max(0,t)/r)-i),o=Math.min(e,a+Math.ceil(n/r)+i*2);return{start:Math.min(a,e),end:o,top:Math.min(a,e)*r,bottom:Math.max(0,e-o)*r}}var x;function ie(e){return new Promise((t,n)=>{let r=document.createElement(`script`);r.src=e,r.onload=()=>t(),r.onerror=()=>{r.remove(),n(Error(`播放器资源加载失败，请重试`))},document.head.append(r)})}function ae(){return x??=(async()=>{let e=window;e.Hls||await ie(`/static/hls-1.7.5.min.js`),e.Artplayer||await ie(`/static/artplayer.js?v=3.0&build=playback-20261212.1`)})().catch(e=>{throw x=void 0,e})}function S(e){let t=e?.video;t&&(t.paused?t.play().catch(()=>{}):t.pause())}function C(e){let t=document.getElementById(`taskList`),n=new Map,r=new Map,i=!1,a,o=async()=>{if(!i){i=!0;try{let i=await e.request(`/v1/operations?limit=50`),a=Array.isArray(i)?i:i.items;for(let e of a)n.delete(e.operationId);let o=[...a,...n.values()],c=[...o,...d().filter(e=>!o.some(t=>t.operationId===e.operationId))],l=new Set(c.map(e=>e.operationId));for(let e of r.keys())l.has(e)||r.delete(e);t.replaceChildren(),c.length||(t.textContent=`还没有文件操作任务`);let u={confirmed:`已完成`,pending:`处理中`,unknown:`待核实`,failed:`失败`,blocked:`不支持`,submitted:`已提交`,prepared:`已排队`,submitting:`处理中`,running:`处理中`,verifying:`核实中`};for(let i of c){i.status===`confirmed`&&(f(i.operationId),r.has(i.operationId)&&r.get(i.operationId)!==`confirmed`&&document.dispatchEvent(new CustomEvent(`operationconfirmed`,{detail:i}))),r.set(i.operationId,i.status);let a=document.createElement(`div`);a.className=`task-row`;let o=document.createElement(`strong`);o.textContent=`${u[i.status]||i.status} · ${i.origin?.path?.split(`/`).at(-1)||`文件操作`}`;let c=document.createElement(`p`);if(c.textContent=i.message||``,a.append(o,c),[`prepared`,`submitting`,`verifying`,`pending`,`unknown`,`submitted`,`running`].includes(i.status)){let t=document.createElement(`button`);t.type=`button`,t.textContent=`核实状态`,t.onclick=async()=>{t.disabled=!0;try{let t=await e.request(`/v1/operations/${encodeURIComponent(i.operationId)}`);n.set(t.operationId,t),n.size>50&&n.delete(n.keys().next().value),await s()}catch(e){c.textContent=e.message}finally{t.disabled=!1}},a.append(t)}t.append(a)}}catch(e){t.textContent=`任务读取失败：${e.message}`}finally{i=!1}}},s=async()=>{i=!1,await o()},c=async()=>{await o(),a=setTimeout(c,1500)};document.addEventListener(`operationschanged`,()=>void o()),document.getElementById(`refreshTasks`).addEventListener(`click`,()=>void o()),c(),window.addEventListener(`pagehide`,()=>clearTimeout(a))}var w=new o,T=new l(w),E=(...e)=>T.fetch(...e),D,oe=!1,O=``,k=!1,se=!1,A={currentTab:`play`,videoStack:[],currentIndex:-1,sources:[],currentSource:null,currentPath:`/`,useTranscode:!1,quickFolders:[],dp:null,isMuted:!0,playMode:`random`,isImagePaused:!1,isSeeking:!1,randomPlaybackSnapshot:null,fastRate:{active:!1,previousRate:1,pointerId:null},archivePath:`root`,editFolderId:null,editFolderIdx:-1,editAccountIdx:-1,ctxFile:null,abortController:{browseFile:null,loadNextVideo:null},uiState:{isLoading:!1,lastFileListScrollTop:0,browseRequestToken:0,selectedPaths:[],pickerPath:`/`,pickerDirs:[],pickerMode:`account`,quickFolderSelectedPath:`/`,quickFolderSource:``,quickFolderPathSource:``,quickFolderPathNeedsSelection:!1,fileSearchQuery:``,pickerSearchQuery:``,quickFolderSearchQuery:``,archiveSearchQuery:``,fileRenderLimit:0},mediaState:{currentIndex:-1,player:null,hlsInstance:null,playRequestToken:0,requestToken:0,preloadInFlight:!1,disableSeekReason:``,seekInFlight:!1,lastSeekAt:0,stalledRecoveryAt:0,playAttemptSeq:0,playbackSessionId:``,playbackSessionMediaKey:``}},j=null,ce=0,le=0,ue=null;function de(e,t=120){let n=null;return(...r)=>{clearTimeout(n),n=setTimeout(()=>e(...r),t)}}function M(e){A.uiState.isLoading=e,document.getElementById(`loading`).style.display=e?`flex`:`none`}function fe(e){return A.abortController[e]&&A.abortController[e].abort(),A.abortController[e]=new AbortController,A.abortController[e].signal}function N(){A.mediaState.currentIndex=A.currentIndex,A.mediaState.player=A.dp,Te()}function P(e){return String(e).replace(/&/g,`&amp;`).replace(/</g,`&lt;`).replace(/>/g,`&gt;`).replace(/"/g,`&quot;`).replace(/'/g,`&#39;`)}var pe=0;window.onload=async()=>{an(),on(),sn(),qe(),ve(),Ke(),ye(),Ge(),me(),Sn(),Je();try{await Gt(),await Bt(),A.configReady=!0}catch(e){A.configReady=!1,M(!1),U(`settings`),X(),document.getElementById(`configLoadStatus`).textContent=`配置暂时无法读取：`+e.message+`。请重试，原配置未清空。`,document.getElementById(`retryConfig`).hidden=!1;return}if(A.sources.length>0){M(!1),A.currentSource=A.sources[0].name;let e=A.sources[0];e.selected_paths&&e.selected_paths.length?e.selected_paths[0]:e.root_path;let t=new URLSearchParams(location.search),n=A.sources.find(e=>e.name===t.get(`source`))||e;A.currentSource=n.name,A.currentPath=t.get(`path`)||n.selected_paths?.[0]||n.root_path||`/`,cn();let r=[`play`,`files`,`archive`,`settings`].includes(t.get(`view`))?t.get(`view`):`play`;U(r),r===`files`&&J(A.currentSource,A.currentPath)}else Q(`请添加源`,`info`),U(`settings`)};function me(){
 const bindSearch=(id,key,render,delay=false)=>{
  const input=document.getElementById(id);
  if(!input)return;
  const update=()=>{
   A.uiState[key]=input.value.trim().toLowerCase();
   render();
  };
  input.addEventListener('input',delay?de(update,120):update);
 };
 bindSearch('fileSearchInput','fileSearchQuery',q,true);
 bindSearch('pickerSearchInput','pickerSearchQuery',We);
 bindSearch('quickFolderSearchInput','quickFolderSearchQuery',X);
 bindSearch('archiveSearchInput','archiveSearchQuery',kt);
 let a=document.getElementById(`archiveSlots`);a&&a.addEventListener(`scroll`,At,{passive:!0}),window.addEventListener(`resize`,At);let o=document.getElementById(`accPath`);o&&o.addEventListener(`input`,()=>{let e=L(o.value||`/`);A.uiState.selectedPaths=[e],Me()})}function he(e,t,n){return t?e.filter(e=>(n(e)||``).toLowerCase().includes(t)):e}function ge(e,t,n,r){let i=document.getElementById(e);i&&(i.textContent=n?r?`匹配 ${t} / ${n}`:`共 ${n} 项`:r?`匹配 0 / 0`:``)}async function F(e){let t=await e.json().catch(()=>({}));return{ok:!(!e.ok||!t||t.status!==`success`&&t.status!==`confirmed`&&t.status!==`pending`),body:t}}function I(e,t){return e&&typeof e.message==`string`&&e.message?e.message:e&&typeof e.detail==`string`&&e.detail?e.detail:e&&e.detail&&typeof e.detail.message==`string`&&e.detail.message?e.detail.message:e&&e.detail&&typeof e.detail.detail==`string`&&e.detail.detail?e.detail.detail:t}function _e(e,t,n){e===`add-folder`?On():e===`add-source`?kn():e===`open-archive-root`?wt(`root`):e===`delete-current-media`?Qt():e===`download-media`?Zt():e===`toggle-mute`?qt():e===`toggle-landscape`?Xt():e===`toggle-fullscreen`?Jt():e===`reload-sources`?Yt():e===`return-random-playback`?ke():e===`switch-tab`?U(t.dataset.tab):e===`ctx-play`?yt():e===`ctx-archive`?bt():e===`ctx-rename`?xt():e===`ctx-delete`?St():e===`ctx-cancel`?Y():e===`go-up-dir`?hn():e===`mkdir-prompt`?Ct():e===`play-folder`?gn():e===`save-folder`?It():e===`cancel-edit-folder`?Ft():e===`save-account`?zt():e===`cancel-edit-account`?Rt():e===`close-archive-drawer`?Tt():e===`archive-back-root`?wt(`root`):e===`archive-handle-slot`?Mt(t.dataset.type||`direct`,decodeURIComponent(t.dataset.path||``),decodeURIComponent(t.dataset.name||``)):e===`archive-move`?Nt(decodeURIComponent(t.dataset.path||``),decodeURIComponent(t.dataset.name||``)):e===`settings-account-edit`?Lt(Number(t.dataset.index)):e===`settings-account-del`?Kt(decodeURIComponent(t.dataset.name||``)):e===`settings-folder-edit`?Pt(t.dataset.id||``):e===`settings-folder-del`?Ut(t.dataset.id||``):e===`settings-folder-del-target`?Wt(t.dataset.id||``):e===`settings-folder-toggle`?Vt(t.dataset.id||``):e===`settings-folder-copy-path`?Ht(t.dataset.id||``):e===`change-source`?ln(decodeURIComponent(t.dataset.source||``)):e===`test-openlist`?Ne():e===`open-folder-picker`?Fe():e===`open-quick-folder-picker`?Le():e===`quick-folder-use-current`?Re():e===`picker-close`?B():e===`picker-up`?Be():e===`picker-enter`?ze(decodeURIComponent(t.dataset.path||`/`)):e===`picker-toggle`?Ve(decodeURIComponent(t.dataset.path||`/`)):e===`picker-add-current`?He():e===`picker-confirm`&&Ue()}function ve(){document.getElementById(`quickFolderSource`).addEventListener(`change`,Ie),document.getElementById(`newFolderPath`).addEventListener(`input`,()=>{let e=R();e&&(A.uiState.quickFolderPathSource=e.name),A.uiState.quickFolderPathNeedsSelection=!1,z()}),document.addEventListener(`click`,e=>{let t=e.target.closest(`[data-action]`);t&&(t.dataset.stopPropagation===`1`&&e.stopPropagation(),_e(t.dataset.action,t,e))}),document.addEventListener(`keydown`,e=>{let t=e.target.closest(`[data-action]`);t&&(e.key===`Enter`||e.key===` `)&&(e.preventDefault(),_e(t.dataset.action,t,e))})}function ye(){document.querySelectorAll(`[data-action]`).forEach(e=>{e.matches(`button,input,select,textarea,a`)||(e.setAttribute(`role`,`button`),e.tabIndex=0,e.getAttribute(`aria-label`)||e.setAttribute(`aria-label`,e.textContent.trim()||e.dataset.action))})}function L(e){return e?(e.startsWith(`/`)?e:`/${e}`).replace(/\/+/g,`/`):`/`}function be(e){return e&&e.random_enabled!==!1}function xe(e){let t=String(e&&(e.driver||e.type||e.driver_name)||`openlist`).toLowerCase();return t===`webdav`||t===`dav`?`webdav`:`openlist`}function Se(e){return xe(e)===`webdav`}function Ce(){return A.sources.find(e=>e.name===A.currentSource)||null}function we(){return!!(A.randomPlaybackSnapshot&&Array.isArray(A.randomPlaybackSnapshot.videoStack)&&A.randomPlaybackSnapshot.videoStack.length>0&&A.randomPlaybackSnapshot.currentIndex>=0)}function Te(){let e=document.getElementById(`returnRandomControl`);if(!e)return;let t=A.currentTab===`play`&&A.playMode!==`random`&&we();e.style.display=t?``:`none`}function Ee(e=null){let t=Se(Ce());document.querySelectorAll(`[data-action="mkdir-prompt"]`).forEach(e=>{e.style.display=t?`none`:``}),Se(e&&e.source?A.sources.find(t=>t.name===e.source):Ce()),document.querySelectorAll(`[data-action="open-archive-root"]`).forEach(e=>{e.style.display=``}),document.querySelectorAll(`[data-action="delete-current-media"]`).forEach(e=>{e.style.display=``}),Te()}function De(){if(A.randomPlaybackSnapshot||A.playMode!==`random`||!Array.isArray(A.videoStack)||A.videoStack.length===0||A.currentIndex<0||!A.videoStack[A.currentIndex])return;let e=A.dp&&A.dp.video,t=e&&Number.isFinite(e.currentTime)?e.currentTime:0;A.randomPlaybackSnapshot={videoStack:A.videoStack.slice(),currentIndex:A.currentIndex,currentTime:t},Te()}function Oe(e){let t=Number(e);if(!Number.isFinite(t)||t<=.5)return;let n=0,r=()=>{let e=A.dp&&A.dp.video;if(!e||!Number.isFinite(e.duration)||e.duration<=0)n++<20&&setTimeout(r,250);else try{e.currentTime=Math.min(Math.max(0,t),Math.max(0,e.duration-.05))}catch{}};setTimeout(r,250)}function ke(){let e=A.randomPlaybackSnapshot;if(!we())return Q(`没有可返回的随机播放`);A.abortController.browseFile&&A.abortController.browseFile.abort(),A.abortController.loadNextVideo&&A.abortController.loadNextVideo.abort(),G(),A.videoStack=e.videoStack.slice(),A.currentIndex=Math.min(e.currentIndex,A.videoStack.length-1),A.playMode=`random`,A.randomPlaybackSnapshot=null;let t=A.videoStack[A.currentIndex];N(),U(`play`),t?(K(t),Oe(e.currentTime),Q(`已返回随机播放`)):W(!0)}function Ae(){return{name:document.getElementById(`accName`).value.trim(),existing_name:A.editAccountIdx>=0?A.sources[A.editAccountIdx].name:null,use_saved_credentials:A.editAccountIdx>=0,url:document.getElementById(`accUrl`).value.trim(),driver:document.getElementById(`accDriver`).value||`openlist`,username:document.getElementById(`accUser`).value.trim(),password:document.getElementById(`accPass`).value,root_path:L(document.getElementById(`accPath`).value.trim()||`/`),random_enabled:!!document.getElementById(`accRandomEnabled`).checked}}function R(){let e=document.getElementById(`quickFolderSource`),t=e&&e.value?decodeURIComponent(e.value):A.currentSource,n=A.sources.find(e=>e.name===t);return n?(A.uiState.quickFolderSource=t,{name:n.name,use_saved_credentials:!0,url:(n.url||``).trim(),driver:xe(n),username:(n.username||``).trim(),password:n.password||``,root_path:L(n.root_path||`/`)}):null}function je(){return A.uiState.pickerMode===`quick_folder`?R():Ae()}function Me(){let e=document.getElementById(`selectedPaths`);e.innerHTML=(A.uiState.selectedPaths.length?A.uiState.selectedPaths:[L(document.getElementById(`accPath`).value||`/`)]).map(e=>`<span class="path-chip">${P(e)}</span>`).join(``)}function z(){let e=document.getElementById(`quickFolderSelectedPath`);if(!e)return;let t=L(document.getElementById(`newFolderPath`).value||A.uiState.quickFolderSelectedPath||`/`);A.uiState.quickFolderSelectedPath=t,e.innerHTML=`<span class="path-chip">${P(t)}</span>`}async function Ne(){let e=Ae();if(!e.url)return Q(`请先填写地址`);try{let t=await E(`/v1/source/test-login`,{method:`POST`,headers:{"Content-Type":`application/json`},body:JSON.stringify({name:e.existing_name||e.name,use_saved_credentials:e.use_saved_credentials,url:e.url,driver:e.driver,username:e.username,password:e.password})});if(!t.ok)return Q((await t.json().catch(()=>({}))).detail||`连接失败`);Q(`连接成功`)}catch{Q(`网络错误`)}}async function Pe(e){let t=je();if(!t?.url)throw Error(`请先配置可用源`);let n=A.uiState.pickerRequestVersion=(A.uiState.pickerRequestVersion||0)+1,r=L(e);resetPickerSearch(),A.uiState.pickerLoading=!0,document.getElementById(`pickerList`).textContent=`正在读取目录…`;try{let e=s(await w.post(`/v1/source/dirs`,{name:t.existing_name||t.name,use_saved_credentials:t.use_saved_credentials,url:t.url,driver:t.driver,username:t.username,password:t.password,path:r,refresh:!0}));if(n!==A.uiState.pickerRequestVersion)return;A.uiState.pickerPath=r,A.uiState.pickerDirs=e,We()}catch(e){if(n===A.uiState.pickerRequestVersion)throw document.getElementById(`pickerList`).textContent=`目录读取失败：`+e.message,e}finally{n===A.uiState.pickerRequestVersion&&(A.uiState.pickerLoading=!1)}}async function Fe(){let e=Ae();if(!e.url)return Q(`请先填写地址`);A.uiState.pickerMode=`account`,A.uiState.pickerSelectedPaths=[...A.uiState.selectedPaths],document.getElementById(`folderPicker`).classList.add(`open`),y(document.getElementById(`folderPicker`),`选择目录`);try{await Pe(e.root_path||`/`)}catch(e){B(),Q(e.message||`打开目录失败`)}}function Ie(){let e=R();if(!e||A.uiState.quickFolderPathSource===e.name)return;let t=L(e.root_path||`/`);A.uiState.quickFolderPathSource=e.name,A.uiState.quickFolderPathNeedsSelection=!0,A.uiState.quickFolderSelectedPath=t,A.uiState.pickerSelectedPaths=[t],A.uiState.pickerRequestVersion=(A.uiState.pickerRequestVersion||0)+1,A.uiState.pickerPath=t,A.uiState.pickerDirs=[],document.getElementById(`newFolderPath`).value=t,z(),Q(`来源已切换，请重新选择收纳路径`)}async function Le(){A.uiState.pickerMode=`quick_folder`;let e=R();if(!e||!e.url)return Q(`请先添加可用账号源`);A.uiState.quickFolderPathSource!==e.name&&Ie();let t=L(document.getElementById(`newFolderPath`).value||e.root_path||`/`);A.uiState.quickFolderSelectedPath=t,A.uiState.pickerSelectedPaths=[t],document.getElementById(`folderPicker`).classList.add(`open`),y(document.getElementById(`folderPicker`),`选择目录`);try{await Pe(t)}catch(e){B(),Q(e.message||`打开目录失败`)}}function Re(){let e=L(A.currentPath||`/`),t=document.getElementById(`quickFolderSource`);t&&A.currentSource&&(t.value=encodeURIComponent(A.currentSource),A.uiState.quickFolderSource=A.currentSource),A.uiState.quickFolderPathSource=A.currentSource,A.uiState.quickFolderPathNeedsSelection=!1,document.getElementById(`newFolderPath`).value=e,A.uiState.quickFolderSelectedPath=e,z(),Q(`已使用当前目录: ${e}`)}function B(){resetPickerSearch(),document.getElementById(`folderPicker`).classList.remove(`open`),A.uiState.pickerRequestVersion=(A.uiState.pickerRequestVersion||0)+1,b(document.getElementById(`folderPicker`))}async function ze(e){try{await Pe(e)}catch(e){Q(e.message||`读取失败`)}}function Be(){if(A.uiState.pickerPath===`/`)return;let e=A.uiState.pickerPath.split(`/`).filter(Boolean);e.pop(),ze(`/${e.join(`/`)}`||`/`)}function Ve(e){let t=L(e);A.uiState.pickerMode===`quick_folder`?(A.uiState.pickerSelectedPaths=[t],A.uiState.quickFolderSelectedPath=t,We(),z()):($().includes(t)?A.uiState.pickerSelectedPaths=$().filter(e=>e!==t):(A.uiState.pickerSelectedPaths=$().filter(e=>{let n=e.endsWith(`/`)?e:e+`/`;return!t.startsWith(n)&&e!==`/`}),$().push(t)),We(),Me())}function He(){Ve(A.uiState.pickerPath)}function Ue(){if(A.uiState.pickerLoading)return Q(`请等待目录读取完成`);if($().length||(A.uiState.pickerSelectedPaths=[L(A.uiState.pickerPath)]),A.uiState.pickerMode===`quick_folder`){let e=L($()[0]);document.getElementById(`newFolderPath`).value=e,A.uiState.quickFolderSelectedPath=e,A.uiState.quickFolderPathSource=R().name,A.uiState.quickFolderPathNeedsSelection=!1,z(),B()}else A.uiState.selectedPaths=[...$()],document.getElementById(`accPath`).value=$()[0],Me(),B()}function resetPickerSearch(){
 A.uiState.pickerSearchQuery='';
 document.getElementById('pickerSearchInput').value='';
 document.getElementById('pickerSearchCount').textContent='';
}
function We(){let e=document.getElementById(`pickerTitle`),t=document.getElementById(`pickerList`);e.textContent=A.uiState.pickerPath;let r=A.uiState.pickerSearchQuery;let i=he(A.uiState.pickerDirs,r,e=>`${e.name||``} ${e.path||``}`);ge(`pickerSearchCount`,i.length,A.uiState.pickerDirs.length,r),t.innerHTML=i.length?i.map(e=>{let t=L(e.path);return`<div class="picker-row"><input type="checkbox" ${$().includes(t)?`checked`:``} data-action="picker-toggle" data-path="${encodeURIComponent(t)}"><div class="name" data-action="picker-enter" data-path="${encodeURIComponent(t)}">${Ze(`direct`,`icon`)} ${P(e.name||``)}</div></div>`}).join(``):`<div style="text-align:center;color:#777;padding:14px 0;">${r?`无匹配目录`:`无子目录`}</div>`,ye()}function Ge(){let e=document.getElementById(`fileList`),t=de(()=>{A.uiState.lastFileListScrollTop=e.scrollTop},80);e.addEventListener(`scroll`,t);let n=de(()=>{A.dp&&typeof A.dp.resize==`function`&&A.dp.resize()},150);window.addEventListener(`resize`,n)}function Ke(){let e=document.getElementById(`fileList`),t=null,n=!1;e.addEventListener(`click`,e=>{let t=e.target.closest(`.file-item`);t&&mn(decodeURIComponent(t.dataset.path||``),t.dataset.isDir===`1`)}),e.addEventListener(`contextmenu`,e=>{let t=e.target.closest(`.file-item`);t&&vt(e,decodeURIComponent(t.dataset.path||``),t.dataset.isDir===`1`)}),e.addEventListener(`touchstart`,e=>{let r=e.target.closest(`.file-item`);r&&(n=!1,t=setTimeout(()=>{n=!0,vt({preventDefault:()=>{}},decodeURIComponent(r.dataset.path||``),r.dataset.isDir===`1`)},600))},{passive:!0}),e.addEventListener(`touchmove`,()=>clearTimeout(t),{passive:!0}),e.addEventListener(`touchend`,()=>{clearTimeout(t),n&&=!1},{passive:!0})}function qe(){document.getElementById(`nav-play`).addEventListener(`click`,e=>{let t=Date.now();A.currentTab===`play`&&t-pe<300?(Q(`🔄 刷新列表`),G(),A.videoStack=[],A.currentIndex=-1,N(),W(!0)):U(`play`),pe=t})}function Je(){document.getElementById(`appBrandBadge`).style.display=`inline-flex`}function V(e,t,n,r,i){try{E(`/v1/playback-debug`,{method:`POST`,headers:{"Content-Type":`application/json`},body:JSON.stringify({attempt_id:e,selection:activePlay?.id||"",elapsed_ms:activePlay?Math.round(performance.now()-activePlay.start):0,phase:t,mode:i||``,source:n?.source||``,raw_path:n?.raw_path||``,detail:r||``})}).catch(()=>{})}catch{}}var H=window.PlaybackPolicy||{},Ye=window.UiPolicy||{};function Xe(e,t=`icon`){return`<svg class="${t}" aria-hidden="true"><use href="#${e}"/></svg>`}function Ze(e,t=`slot-icon icon`){return Xe(Ye.folderIconId?Ye.folderIconId(e):e===`group`?`i-folder-open`:`i-folder`,t)}function Qe(e){return H.shouldUseDirectFailCacheFromStorage?H.shouldUseDirectFailCacheFromStorage(localStorage,e):!1}function $e(e){H.markDirectFailInStorage&&H.markDirectFailInStorage(localStorage,e)}var et=`hls_compat_cache_v1`,tt=864e5;function nt(e){return`${String(e?.source||``)}::${String(e?.raw_path||``)}`}function rt(e){try{let t=JSON.parse(localStorage.getItem(et)||`{}`)[nt(e)];return!!t&&Date.now()<Number(t.until||0)}catch{return!1}}function it(e){try{let t=JSON.parse(localStorage.getItem(et)||`{}`);t[nt(e)]={until:Date.now()+tt},localStorage.setItem(et,JSON.stringify(t))}catch{}}function at(){let e=String(navigator.userAgent||``);return/Android|iPhone|iPad|iPod/i.test(e)?!0:Number(navigator.maxTouchPoints||0)>1&&window.matchMedia&&window.matchMedia(`(max-width: 900px)`).matches}async function ot(e,t){return!e||e.type===`image`?{ok:!0,profile:null}:e.playback_profile?{ok:!0,profile:e.playback_profile}:(e.playback_profile_promise||=E(`/v1/playback/profile?${new URLSearchParams({source:String(e.source||``),path:String(e.raw_path||``)}).toString()}`,{cache:`no-store`,signal:t}).then(async response=>{if(t?.aborted)return {ok:false};let tResponse=response;if(tResponse.ok){let n=await tResponse.json();return e.playback_profile=n,{ok:!0,profile:n}}let n=`profile_probe_failed`;try{let e=await tResponse.json();n=String(e?.detail?.error_type||n)}catch{}return e.playback_profile={direct_safe:!1,preferred_route:`hls`,reason:n},{ok:n!==`no_video_stream`,profile:e.playback_profile,errorType:n}}).catch(()=>(e.playback_profile={direct_safe:!1,preferred_route:`hls`,reason:`profile_probe_failed`},{ok:!0,profile:e.playback_profile})).finally(()=>{delete e.playback_profile_promise}),e.playback_profile_promise)}function st(e){return`${String(e?.source||``)}::${String(e?.raw_path||``)}`}let activePlay = null;
let lastSelection = -Infinity;
window.addEventListener("pagehide", (event) => {
  if (!event.persisted) G();
});
function closePlayback(id) {
  if (id)
    void E("/v1/playback/sessions/" + encodeURIComponent(id), {
      method: "DELETE",
      keepalive: true,
    }).catch(() => {});
}
function retryPlayback() {
  xn();
  const media = A.videoStack[A.currentIndex];
  if (!media) return W(true);
  delete media.playback_profile;
  G();
  return K(media);
}
function operationResult(op) {
  const item = finish(op);
  if (
    item?.interrupted &&
    item.interrupted === activePlay &&
    op.status !== "confirmed"
  ) {
    const media = activePlay.media;
    const position = item.position;
    G();
    delete media.playback_profile;
    K(media, { resume: position });
  }
}
async function ct(e, run) {
  let t = st(e);
  if (!t) return;
  let n = await E(`/v1/playback/sessions`, {
    method: `POST`,
    // A submitted POST may already have created a session. Close late results below.
    keepalive: true,
    headers: { "content-type": `application/json` },
    body: JSON.stringify({
      source: e.source,
      path: e.raw_path,
      mode: A.playMode === `file` ? `library` : `feed`,
    }),
  });
  if (!n.ok) {
    if ([400, 401, 403, 404, 422].includes(n.status))
      throw Error(n.status === 404 ? "资源已不存在" : "无法读取此媒体");
    return null;
  }
  let r = await n.json();
  if (run !== activePlay) {
    closePlayback(r.session_id);
    return;
  }
  return (
    (e.playback_session = { ...r, key: t }),
    (A.mediaState.playbackSessionId = r.session_id || ``),
    (A.mediaState.playbackSessionMediaKey = t),
    e.playback_session
  );
}
function lt(e, t, n = !1) {
  return (
    e &&
    t &&
    Number.isFinite(t.currentTime) &&
    E(`/v1/playback/sessions/${encodeURIComponent(e)}/progress`, {
      method: `PUT`,
      keepalive: !0,
      headers: { "content-type": `application/json` },
      body: JSON.stringify({
        position_seconds: t.currentTime,
        duration_seconds: Number.isFinite(t.duration) ? t.duration : 0,
        completed: n,
      }),
    }).catch(() => {})
  );
}
function ut(e) {
  let t = Qe(e);
  return {
    directFailCached: t,
    routePlan: H.buildPlaybackRoutePlan
      ? H.buildPlaybackRoutePlan({
          manualTranscodeEnabled: A.useTranscode,
          hasDirectFailCache: t,
          directSafe: e?.playback_profile?.direct_safe === !0,
          mobileRisky: !!e?.mobile_risky || at(),
          recommendTranscode: !!e?.recommend_transcode,
          hasDirectUrl: !!e?.url,
          hasHlsUrl: !!e?.hls_url,
          hasTranscodeUrl: !!e?.transcode_url,
        })
      : [A.useTranscode && e?.transcode_url ? `transcode` : `direct`],
  };
}
function dt(e) {
  let t = ut(e),
    n = e?.playback_session?.route;
  return {
    routePlan: prioritize(t.routePlan, n, A.useTranscode, t.directFailCached),
    attemptedRoutes: new Set(),
    hlsMediaRecoveries: 0,
    hlsCompatAttempted: rt(e),
    hlsVariant: rt(e) ? `compat` : ``,
    resumeTime: Number(e?.playback_session?.resume_position || 0),
    directFailCached: t.directFailCached,
  };
}
function ft(e, t, n = ``) {
  if (t === `hls`) {
    let t = e.hls_url || ``;
    return !t || n !== `compat`
      ? t
      : `${t}${t.includes(`?`) ? `&` : `?`}variant=compat`;
  }
  return t === `transcode` ? e.transcode_url || `` : e.url || ``;
}
async function pt(e, t = `direct`, signal) {
  let n = H.getPlaybackProbeRequest
    ? H.getPlaybackProbeRequest(t)
    : t === `direct`
      ? { method: `GET`, headers: { Range: `bytes=0-0` } }
      : { method: `HEAD`, headers: {} };
  try {
    let r = await E(e, {
        method: n.method,
        signal,
        cache: `no-store`,
        headers: n.headers,
      }),
      i = r.headers.get(`content-range`) || ``;
    if (t === `direct` && r.status === 206 && i) {
      try {
        await r.body?.cancel();
      } catch {}
      return { ok: !0, rangeSupported: !0, status: r.status };
    }
    if (r.ok) {
      try {
        await r.body?.cancel();
      } catch {}
      return { ok: !0, rangeSupported: t !== `direct`, status: r.status };
    }
    let a = r.headers.get(`x-tikplayer-error-type`) || ``,
      o = ``;
    try {
      let e = await r.clone().json(),
        t = e && e.detail ? e.detail : e;
      ((a = String(t?.error_type || ``)), (o = String(t?.message || ``)));
    } catch {}
    return { ok: !1, status: r.status, errorType: a, message: o };
  } catch (e) {
    return {
      ok: !1,
      errorType: `upstream_unavailable`,
      message: String((e && e.message) || e || ``),
    };
  }
}
function mt(e) {
  let t = document.getElementById(`mediaNameOverlay`);
  if (!t) return;
  let n =
    H.shouldShowMediaName && H.shouldShowMediaName(e) && H.getDisplayMediaName
      ? H.getDisplayMediaName(e)
      : ``;
  ((t.textContent = n), (t.style.display = n ? `block` : `none`));
}
function U(e) {
  if ([`play`, `files`, `archive`, `settings`].includes(e)) {
    if (k && A.currentTab !== e) {
      if (!confirm(`有未保存的修改，是否离开？`)) return;
      k = !1;
    }
    (document
      .querySelectorAll(`.page`)
      .forEach((t) => t.classList.toggle(`active`, t.id === `page-` + e)),
      document
        .querySelectorAll(`.nav-item`)
        .forEach((t) =>
          t.classList.toggle(
            `active`,
            t.dataset.tab === e || (e === `play` && t.id === `nav-play`),
          ),
        ),
      A.currentTab === `archive` &&
        e !== `archive` &&
        ((A.uiState.quickFolderSearchQuery = ``),
        (document.getElementById(`quickFolderSearchInput`).value = ``),
        X()),
      (A.currentTab = e),
      (document.body.dataset.view = e),
      e === `files` || vn() ? q(!0) : gt(),
      e === `play` && A.currentIndex < 0 && se && W(!0),
      yn(),
      Je(),
      Te());
  }
}
async function W(e = !0) {
  let t = fe(`loadNextVideo`),
    n = ++A.mediaState.requestToken,
    r = e ? A.currentIndex + 1 : A.currentIndex - 1;
  if (r < 0) return Q(`已经是第一个了`);
  (G(), M(!0));
  let i;
  if (r < A.videoStack.length) ((i = A.videoStack[r]), (A.currentIndex = r));
  else {
    if (A.playMode === `folder` || A.playMode === `file`)
      return (M(!1), Q(`列表播放完毕`));
    try {
      let e = await E(`/v1/get_video`, { signal: t });
      if (!e.ok) throw Error();
      if (n !== A.mediaState.requestToken) return;
      ((i = await e.json()),
        A.videoStack.push(i),
        A.videoStack.length > 160 && (A.videoStack.shift(), r--),
        (A.currentIndex = r),
        N());
    } catch (e) {
      if (e.name === `AbortError`) return;
      (bn(`来源暂时无法读取，请重试`), M(!1));
      return;
    }
  }
  if (
    A.playMode === `random` &&
    A.videoStack.length > 160 &&
    A.currentIndex > 80
  ) {
    let e = Math.min(A.currentIndex - 80, A.videoStack.length - 160);
    (A.videoStack.splice(0, e), (A.currentIndex -= e));
  }
  (N(), K(i), setTimeout(() => en(n, A.currentIndex), 1500));
}
function G(keepSelection = false) {
  if (!keepSelection && activePlay) {
    const old = activePlay;
    V(
      A.mediaState.playAttemptSeq,
      "selection_closed",
      old.media,
      old.reason || "leave",
      "",
    );
    activePlay = null;
    clearTimeout(old.timer);
    old.controller.abort();
    const id = old.media.playback_session?.session_id;
    const video = A.dp?.video;
    delete old.media.playback_session;
    A.mediaState.playbackSessionId = "";
    if (id)
      Promise.resolve(
        video?.currentTime > 0 && old.save !== false ? lt(id, video) : null,
      ).finally(() => closePlayback(id));
  }
  A.mediaState.rendererSequence = (A.mediaState.rendererSequence || 0) + 1;
  if (
    (Z(`reset-player`),
    A.mediaState.disposeRoute?.(),
    (A.mediaState.disposeRoute = null),
    (A.isSeeking = !1),
    clearTimeout(j),
    (A.isImagePaused = !1),
    (A.mediaState.playRequestToken += 1),
    (A.mediaState.seekInFlight = !1),
    (A.mediaState.lastSeekAt = 0),
    (A.mediaState.stalledRecoveryAt = 0),
    A.mediaState.hlsInstance)
  ) {
    try {
      (A.mediaState.hlsInstance.stopLoad(),
        A.mediaState.hlsInstance.detachMedia(),
        A.mediaState.hlsInstance.destroy());
    } catch {}
    A.mediaState.hlsInstance = null;
  }
  if (A.dp && A.dp.video)
    try {
      (A.dp.video.pause(),
        (A.dp.video.muted = !0),
        (A.dp.video.src = ``),
        A.dp.video.load(),
        A.dp.video.remove());
    } catch {}
  if (A.dp) {
    try {
      A.dp.destroy();
    } catch {}
    A.dp = null;
  }
  N();
  let e = document.getElementById(`player`);
  (e.classList.remove(`landscape-mode`),
    (e.innerHTML = ``),
    (e.style.display = `none`),
    (document.getElementById(`image-viewer`).style.display = `none`),
    (document.getElementById(`progressCurrent`).style.width = `0%`),
    document.getElementById(`playIcon`).classList.remove(`show`),
    mt(null));
}
async function K(e, t = {}) {
  if (t.context && t.context.run !== activePlay) return;
  if (!t.context && activePlay) G();
  const run = t.context?.run || {
    media: e,
    id: crypto.randomUUID?.() || String(Date.now()),
    controller: new AbortController(),
    start: performance.now(),
    save: true,
  };
  activePlay = run;
  const signal = run.controller.signal;
  const valid = () => run === activePlay && !signal.aborted;
  const fail = (message) => {
    if (valid()) {
      run.reason ||= "failure";
      G();
      M(false);
      bn(message);
    }
  };
  const arm = () => {
    clearTimeout(run.timer);
    run.deadline = performance.now() + 12000;
    run.timer = setTimeout(() => {
      if (!document.hidden && !run.paused) {
        run.reason = "timeout";
        fail("加载超时，请重试或检查来源");
      }
    }, 12000);
  };
  if (e.type !== "image" && !t.context) arm();
  let n = (A.mediaState.rendererSequence =
      (A.mediaState.rendererSequence || 0) + 1),
    r = A.mediaState.requestToken;
  xn();
  let i = document.getElementById(`player`),
    a = document.getElementById(`image-viewer`);
  if ((mt(e), Ee(e), e.type === `image`)) {
    ((A.mediaState.disableSeekReason = `当前为图片`),
      (a.style.backgroundImage = `url('${e.url}')`),
      (a.style.display = `block`),
      M(!1),
      $t());
    return;
  }
  if (!t.context) {
    const rapid = run.start - lastSelection < 160;
    lastSelection = run.start;
    if (rapid) {
      await new Promise((done) => setTimeout(done, 85));
      if (!valid()) return;
    }
  }
  try {
    await ae();
  } catch (e) {
    fail(e.message);
    return;
  }
  if (n !== A.mediaState.rendererSequence || r !== A.mediaState.requestToken)
    return;
  if (
    ((Artplayer.RECONNECT_TIME_MAX = 1),
    (Artplayer.RECONNECT_SLEEP_TIME = 1e3),
    !t.context)
  ) {
    M(!0);
    let t = await ot(e, signal);
    if (!valid()) return;
    V(0, "profile_ready", e, "", "");
    if (n !== A.mediaState.rendererSequence || r !== A.mediaState.requestToken)
      return;
    if (!t.ok) {
      clearTimeout(run.timer);
      (M(!1),
        Q(`当前文件没有可播放的视频轨道`),
        A.playMode !== `file` && W(!0));
      return;
    }
    try {
      await ct(e, run);
    } catch (err) {
      if (valid()) fail(err.message);
      return;
    }
    if (
      !valid() ||
      n !== A.mediaState.rendererSequence ||
      r !== A.mediaState.requestToken
    )
      return;
    V(0, "session_ready", e, e.playback_session?.route || "", "");
  }
  let o = t.context || dt(e),
    s =
      t.route ||
      (H.nextUnattemptedPlaybackRoute
        ? H.nextUnattemptedPlaybackRoute(o.routePlan, o.attemptedRoutes)
        : o.routePlan.find((e) => !o.attemptedRoutes.has(e)));
  o.run = run;
  if (t.resume > 0) o.resumeTime = t.resume;
  if (!s) {
    (M(!1), Q(`当前资源所有播放链路均失败，自动下一条`), W(!0));
    return;
  }
  let c = (s === `hls` && (t.hlsVariant || o.hlsVariant)) || ``,
    l = ft(e, s, c);
  if (!l) {
    (o.attemptedRoutes.add(s), K(e, { context: o }));
    return;
  }
  (o.attemptedRoutes.add(s), (o.hlsMediaRecoveries = 0));
  let u = s === `transcode`;
  if (u && o.resumeTime > 0 && A.playMode === "file") {
    fail("流式转码无法恢复原位置，请重试或关闭手动转码");
    return;
  }
  if (u && o.resumeTime > 0) {
    Q("当前转码不支持定位，已从头播放");
    o.resumeTime = 0;
  }
  run.save = true;
  if (s !== "direct")
    l +=
      (l.includes("?") ? "&" : "?") +
      "budget_ms=" +
      Math.max(
        100,
        Math.floor(run.deadline - performance.now() - (s === "hls" ? 3000 : 0)),
      );
  ((A.mediaState.disableSeekReason = u
    ? `转码流暂不支持拖动定位，请关闭转码后重试`
    : ``),
    (i.style.display = `block`),
    M(!0));
  let d = ++A.mediaState.playRequestToken,
    f = ++A.mediaState.playAttemptSeq,
    p = !1,
    m = !1,
    h = null,
    g = null,
    _ = null,
    v = null,
    y = null,
    b = 0,
    ee = Date.now(),
    te = 0,
    ne = 0,
    re = 0,
    x = () => {
      (h && clearTimeout(h),
        g && clearTimeout(g),
        _ && clearTimeout(_),
        (h = null),
        (g = null),
        (_ = null));
    };
  const events = new AbortController();
  A.mediaState.disposeRoute = () => {
    events.abort();
    ((m = !0),
      x(),
      y && v !== null && (y.cancelVideoFrameCallback?.(v), (v = null)));
  };
  let ie = (t) => {
      m || s !== `hls` || c === `compat` || o.hlsCompatAttempted
        ? S(t)
        : ((m = !0),
          x(),
          (o.hlsCompatAttempted = !0),
          (o.hlsVariant = `compat`),
          it(e),
          V(f, `hls_compat_retry`, e, t, s),
          G(true),
          setTimeout(
            () => K(e, { context: o, route: `hls`, hlsVariant: `compat` }),
            0,
          ));
    },
    S = (t, n = {}) => {
      if (m || d !== A.mediaState.playRequestToken) return;
      const pending = pendingFor(e);
      if (pending) {
        pending.interrupted = run;
        pending.position = A.dp?.video?.currentTime || o.resumeTime;
        clearTimeout(run.timer);
        V(f, "operation_wait", e, "", s);
        G(true);
        M(false);
        Q("文件操作中，正在核实结果…");
        return;
      }
      if (p && ne) {
        arm();
        p = false;
      }
      ((m = !0), x());
      let r = A.dp && A.dp.video;
      if (
        (r &&
          Number.isFinite(r.currentTime) &&
          (o.resumeTime = Math.max(o.resumeTime || 0, r.currentTime || 0)),
        s === `direct` && canCache(t) && $e(e),
        V(f, n.terminal ? `terminal` : `route_fail`, e, String(t || ``), s),
        G(true),
        n.terminal)
      ) {
        fail(t === "not_found" ? "资源已不存在" : "来源暂时无法访问，请重试");
        return;
      }
      let i = H.nextUnattemptedPlaybackRoute
        ? H.nextUnattemptedPlaybackRoute(o.routePlan, o.attemptedRoutes)
        : o.routePlan.find((e) => !o.attemptedRoutes.has(e));
      i
        ? (Q(
            `播放异常，切换${i === `hls` ? `HLS` : i === `transcode` ? `转码` : `原始流`}`,
          ),
          setTimeout(() => K(e, { context: o, route: i }), 0))
        : (M(!1), Q(`当前资源加载失败，自动下一条`), W(!0));
    };
  (console.info(`[play:${f}] start`, {
    activeRoute: s,
    routePlan: o.routePlan,
    attemptedRoutes: Array.from(o.attemptedRoutes),
  }),
    V(f, `start`, e, c || `default`, s));
  let C = await pt(l, s, signal);
  if (d !== A.mediaState.playRequestToken) return;
  V(f, "probe", e, String(C.status || 0), s);
  if (!C.ok) {
    let e = H.isTerminalPlaybackError
      ? H.isTerminalPlaybackError(C.errorType)
      : !1;
    S(C.errorType || `http_${C.status || 0}`, {
      terminal: e || [401, 403, 404].includes(C.status),
    });
    return;
  }
  (s === `direct` &&
    !C.rangeSupported &&
    V(f, `direct_range_degraded`, e, `http_${C.status || 0}`, s),
    (h = setTimeout(
      () => {
        p || document.hidden || run.paused || S(`startup_timeout`);
      },
      Math.max(
        100,
        Math.min(
          s === "direct" ? 4000 : s === "hls" ? 8000 : 12000,
          run.deadline - performance.now() - (s === "hls" ? 3000 : 0),
        ),
      ),
    )));
  let w = s === `hls` || /\.m3u8(\?|$)/i.test(l);
  try {
    A.dp = new Artplayer({
      container: i,
      url: l,
      autoplay: !0,
      loop: !1,
      muted: A.isMuted,
      poster: e.img_url || ``,
      setting: !0,
      volume: 0.7,
      fullscreenWeb: !0,
      airplay: !0,
      pip: !0,
      playsInline: !0,
      type: w ? `m3u8` : `mp4`,
      customType: {
        m3u8: function (t, n) {
          if (Hls.isSupported()) {
            let r = new Hls({
              enableWorker: !0,
              lowLatencyMode: !1,
              startPosition: 0,
              backBufferLength: 30,
              maxBufferLength: 24,
              maxBufferHole: 0.1,
            });
            r.once(Hls.Events.MANIFEST_PARSED, () => {
              if (!m) V(f, "manifest", e, "", s);
            });
            r.once(Hls.Events.FRAG_BUFFERED, () => {
              if (!m) V(f, "first_segment", e, "", s);
            });
            (r.loadSource(n),
              r.attachMedia(t),
              (t._hls = r),
              (A.mediaState.hlsInstance = r),
              r.on(Hls.Events.ERROR, function (t, n) {
                if (!n.fatal || m) return;
                if ([401, 403, 404, 503, 507].includes(n.response?.code)) {
                  S(n.response.code === 404 ? "not_found" : "upstream_busy", {
                    terminal: true,
                  });
                  return;
                }
                V(
                  f,
                  `hls_error`,
                  e,
                  `${n.type || `unknown`}:${n.details || ``}`,
                  s,
                );
                let i = H.classifyHlsFatalError
                  ? H.classifyHlsFatalError({
                      type: n.type,
                      mediaRecoveries: o.hlsMediaRecoveries,
                    })
                  : { action: `next_route`, reason: `hls_fatal_${n.type}` };
                if (i.action === `recover_media`) {
                  ((o.hlsMediaRecoveries += 1),
                    V(f, `hls_recover_media`, e, i.reason, s));
                  try {
                    r.recoverMediaError();
                  } catch {
                    S(`hls_recover_media_failed`);
                  }
                } else S(i.reason);
              }));
          } else
            t.canPlayType(`application/vnd.apple.mpegurl`)
              ? ((t.src = n), (A.mediaState.hlsInstance = null))
              : S(`hls_not_supported`);
        },
      },
    });
  } catch (e) {
    S(`player_init:${String((e && e.message) || e || ``)}`);
    return;
  }
  N();
  let T = A.dp.video;
  if (((y = T), !T)) {
    S(`video_element_missing`);
    return;
  }
  let E = typeof T.requestVideoFrameCallback == `function`;
  ((T.muted = A.isMuted),
    (T.playsInline = !0),
    T.setAttribute(`playsinline`, `true`),
    T.setAttribute(`webkit-playsinline`, `true`),
    T.setAttribute(`x5-playsinline`, `true`),
    (T.preload = `metadata`));
  let D = () => {
      ((ee = Date.now()),
        (b = 0),
        g && clearTimeout(g),
        (g = null),
        p && !A.mediaState.seekInFlight && M(!1));
    },
    oe = (e) => {
      document.hidden ||
        T.paused ||
        T.ended ||
        A.mediaState.seekInFlight ||
        ((b ||= Date.now()),
        g && clearTimeout(g),
        (g = setTimeout(() => {
          !document.hidden &&
            (H.shouldTriggerPlaybackWatchdog
              ? H.shouldTriggerPlaybackWatchdog({
                  now: Date.now(),
                  stalledAt: b,
                  lastProgressAt: ee,
                  timeoutMs: 8e3,
                  readyState: T.readyState,
                  paused: T.paused,
                  ended: T.ended,
                  seeking: A.mediaState.seekInFlight,
                })
              : T.readyState < 3) &&
            S(`watchdog_${e}`);
        }, 8100)));
    },
    O = () => {
      if (
        m ||
        d !== A.mediaState.playRequestToken ||
        (s !== `direct` && s !== `hls`)
      )
        return;
      _ && clearTimeout(_);
      let e = s === `hls` ? 6e3 : 8100;
      _ = setTimeout(() => {
        if (m || d !== A.mediaState.playRequestToken) return;
        if (document.hidden || T.paused || T.seeking) {
          O();
          return;
        }
        let t =
            typeof T.getVideoPlaybackQuality == `function`
              ? T.getVideoPlaybackQuality()
              : null,
          n =
            ne > 0 ||
            Number(t?.totalVideoFrames || 0) > 0 ||
            Number(T.webkitDecodedFrameCount || 0) > 0;
        s === `hls` && !n && Number(T.currentTime || 0) > 0.5
          ? ie(`hls_no_video_frames`)
          : H.shouldTriggerNoFrameWatchdog &&
              H.shouldTriggerNoFrameWatchdog({
                route: s,
                now: Date.now(),
                playbackStartedAt: te,
                lastFrameAt: ne,
                currentTime: T.currentTime,
                videoWidth: T.videoWidth,
                videoHeight: T.videoHeight,
                frameCallbackSupported: E,
                timeoutMs: e,
                paused: T.paused,
                ended: T.ended,
                seeking: A.mediaState.seekInFlight,
              })
            ? S(`no_video_frames`)
            : m || O();
      }, e);
    },
    k = () => {
      !m &&
        E &&
        v === null &&
        (v = T.requestVideoFrameCallback(() => {
          if (!m && !ne) {
            clearTimeout(run.timer);
            V(f, "first_frame", e, "", s);
          }
          ((v = null), (ne = Date.now()), k());
        }));
    };
  const listen = (name, fn, options = {}) =>
    T.addEventListener(name, fn, { ...options, signal: events.signal });
  document.addEventListener(
    "visibilitychange",
    () => {
      if (document.hidden) {
        clearTimeout(run.timer);
        clearTimeout(h);
      } else if (!p && !run.paused) arm();
    },
    { signal: events.signal },
  );
  (listen(
    `loadedmetadata`,
    () => {
      if (o.resumeTime > 0 && Number.isFinite(T.duration))
        try {
          T.currentTime = Math.min(
            o.resumeTime,
            Math.max(0, T.duration - 0.05),
          );
        } catch {}
    },
    { once: !0 },
  ),
    listen(
      `canplay`,
      () => {
        (D(),
          V(f, `canplay`, e, ``, s),
          Promise.resolve(T.play()).catch(() => {
            if (m) return;
            T.muted = true;
            T.play().catch((err) => {
              if (!m && err.name === "NotAllowedError") {
                run.paused = true;
                clearTimeout(h);
                clearTimeout(run.timer);
                M(false);
                Q("请点击播放");
              }
            });
          }));
      },
      { once: !0 },
    ),
    listen(`playing`, () => {
      run.paused = false;
      if (!E || ne) clearTimeout(run.timer);
      ((p = !0),
        (te = Date.now()),
        k(),
        O(),
        D(),
        h && clearTimeout(h),
        (h = null),
        V(f, `playing`, e, ``, s),
        M(!1));
    }),
    listen(`timeupdate`, () => {
      if (!E && !ne && T.currentTime > 0 && T.videoWidth > 0) {
        ne = Date.now();
        V(f, "frame_proxy", e, "", s);
      }
      let t = document.getElementById(`progressBar`);
      (t.setAttribute(
        `aria-valuenow`,
        String(Math.round((T.currentTime / (T.duration || 1)) * 100)),
      ),
        t.setAttribute(`aria-valuetext`, Math.floor(T.currentTime) + `秒`),
        D(),
        T.duration &&
          (document.getElementById(`progressCurrent`).style.width =
            (T.currentTime / T.duration) * 100 + `%`),
        Date.now() - re >= 5e3 &&
          ((re = Date.now()), lt(e?.playback_session?.session_id, T)));
    }),
    listen(`progress`, D),
    listen(`seeking`, () => {
      ((A.mediaState.seekInFlight = !0), M(!0));
    }),
    listen(`seeked`, () => {
      ((A.mediaState.seekInFlight = !1), D(), M(!1));
    }),
    listen(`waiting`, () => {
      (M(!0), V(f, `waiting`, e, ``, s), oe(`waiting`));
    }),
    listen(`stalled`, () => {
      (M(!0), V(f, `stalled`, e, ``, s), oe(`stalled`));
    }),
    listen(`pause`, () => {
      if (!T.error) {
        run.paused = true;
        clearTimeout(run.timer);
        clearTimeout(h);
      }
      (g && clearTimeout(g), (g = null));
    }),
    listen(`ended`, () => {
      (x(),
        lt(e?.playback_session?.session_id, T, !0),
        d === A.mediaState.playRequestToken &&
          ((T.currentTime = 0), Promise.resolve(A.dp.play()).catch(() => {})));
    }),
    listen(`error`, () => {
      let e = T.error;
      S(e ? `video_error_${e.code}` : `video_error`);
    }),
    A.dp.on(`error`, (e, t) => {
      t >= Artplayer.RECONNECT_TIME_MAX && S(`artplayer_reconnect_exhausted`);
    }));
}
var ht=null;function gt(){O=``,ht&&=(ht.disconnect(),null),A.uiState.fileRenderLimit=0;let e=document.getElementById(`fileList`);e&&(e.innerHTML=``)}function q(e=!0){let t=document.getElementById(`fileList`);if(!t)return;if(A.currentTab!==`files`&&!vn()){gt();return}let n=Array.isArray(A.currentFileList)?A.currentFileList:[],r=A.uiState.fileSearchQuery||``,i=he(n,r,e=>`${e.name||``} ${e.path||``}`);if(ge(`fileSearchCount`,i.length,n.length,r),!i.length){t.innerHTML=`<div class="list-message">`+(r?`没有匹配结果`:`此目录为空`)+`</div>`;return}e&&(t.scrollTop=A.uiState.lastFileListScrollTop||0,O=``);let a=re(i.length,t.scrollTop,t.clientHeight||600,64,8),o=a.start+`:`+a.end+`:`+r+`:`+i.length;if(!e&&o===O)return;O=o;let s=t.querySelector(`.file-item:focus`)?.dataset.path;if(t.innerHTML=`<div aria-hidden="true" style="height:${a.top}px"></div>`+i.slice(a.start,a.end).map(e=>`
 <div class="file-item" role="button" tabindex="0" title="${P(e.name)}" data-path="${encodeURIComponent(e.path)}" data-is-dir="${e.is_dir?`1`:`0`}">
 <svg class="file-icon icon" aria-hidden="true"><use href="#i-${e.is_dir?`folder`:`file-video`}"/></svg>
 <div class="file-info"><div class="file-name">${P(e.name)}</div><div class="file-meta">${e.is_dir?`目录`:(Number(e.size||0)/1048576).toFixed(1)+` MB`}</div></div></div>`).join(``)+`<div aria-hidden="true" style="height:${a.bottom}px"></div>`,s){let e=[...t.querySelectorAll(`.file-item`)].find(e=>e.dataset.path===s);e?e.focus({preventScroll:!0}):t.focus({preventScroll:!0})}A.uiState.fileRenderLimit=a.end-a.start}function _t(e){let t=document.getElementById(`goUpBtn`);t&&(t.disabled=L(e||A.currentPath||`/`)===`/`)}async function J(e,t,n={}){if(!e)return;let r=e!==A.lastGoodLocation?.source||t!==A.lastGoodLocation?.path;A.currentSource=e,A.currentPath=t,r&&(A.uiState.lastFileListScrollTop=0,A.uiState.fileSearchQuery=``,document.getElementById(`fileSearchInput`).value=``),yn();let i=fe(`browseFile`),o=++A.uiState.browseRequestToken,c=document.getElementById(`libraryStatus`);c.textContent=`正在读取目录…`,c.dataset.state=`loading`;try{let r=s(await w.request(a(`/v1/browse`,e,t)+(n.refresh?`&refresh=true`:``),{signal:i}));if(o!==A.uiState.browseRequestToken)return;A.currentFileList=r,A.lastGoodLocation={source:e,path:t},document.getElementById(`breadcrumb`).textContent=t,_t(t),c.textContent=``,c.dataset.state=`ready`,q(!0),Ee()}catch(n){if(i.aborted||o!==A.uiState.browseRequestToken)return;let r=A.lastGoodLocation?.source===e&&A.lastGoodLocation?.path===t;r||(A.currentFileList=[],document.getElementById(`fileList`).replaceChildren()),c.dataset.state=`error`,c.replaceChildren();let a=document.createElement(`span`);a.textContent=`暂时无法读取 ${e}：${n.message}`+(r?`（显示上次结果）`:``);let s=document.createElement(`button`);s.textContent=`重试`,s.onclick=()=>J(e,t,{refresh:!0}),c.append(a,s)}}function vt(e,t,n){e.preventDefault(),A.ctxFile={path:t,isDir:n},document.getElementById(`contextTitle`).innerText=t.split(`/`).pop();let r=Se(Ce());document.querySelectorAll(`#fileContextMenu [data-action="ctx-archive"], #fileContextMenu [data-action="ctx-rename"]`).forEach(e=>{e.style.display=r?`none`:``}),document.querySelectorAll(`#fileContextMenu [data-action="ctx-delete"]`).forEach(e=>{e.style.display=r&&A.ctxFile.isDir?`none`:``}),document.getElementById(`fileContextMenu`).classList.add(`open`),document.getElementById(`contextBackdrop`).classList.add(`open`),y(document.getElementById(`fileContextMenu`),`文件操作`)}function Y(){document.getElementById(`contextBackdrop`).classList.remove(`open`),document.getElementById(`fileContextMenu`).classList.remove(`open`),b(document.getElementById(`fileContextMenu`))}function yt(){Y(),mn(A.ctxFile.path,A.ctxFile.isDir)}function bt(){Y(),A.ctxMoveTarget={source:A.currentSource,raw_path:A.ctxFile.path},wt(`root`)}async function xt(){Y();let e=prompt(`重命名为:`,A.ctxFile.path.split(`/`).pop());if(e)try{let{ok:t,body:n}=await F(await E(`/v1/fs/rename`,{method:`POST`,headers:{"Content-Type":`application/json`},body:JSON.stringify({source:A.currentSource,path:A.ctxFile.path,new_name:e})}));if(!t)return Q(I(n,`重命名失败`));await J(A.currentSource,A.currentPath),Q(n.status===`pending`?`已提交，稍后刷新确认`:`重命名成功`)}catch{Q(`网络错误`)}}async function St(){let e={sourceKey:A.currentSource,path:A.ctxFile.path},t=A.ctxFile.isDir;if(Y(),t)return Q(`目录请使用收纳目标中的“删除空目录”`);confirm(`删除文件：`+e.path+`？`)&&await Tn(e)}async function Ct(){let e=prompt(`文件夹名称:`);if(!e)return;let t=(A.currentPath===`/`?``:A.currentPath)+`/`+e;try{let e=await E(`/v1/fs/mkdir`,{method:`POST`,headers:{"Content-Type":`application/json`},body:JSON.stringify({source:A.currentSource,path:t})});if(!e.ok)return Q((await e.json().catch(()=>({}))).detail||`创建失败`);await J(A.currentSource,A.currentPath,{refresh:!0}),Q(`创建成功`)}catch{Q(`网络错误`)}}function wt(e){let t=A.ctxMoveTarget||A.videoStack[A.currentIndex];A.ctxMoveTarget=null;try{D.open(t)}catch(e){Q(e.message)}}function Tt(){D.close(),A.ctxMoveTarget=null}function Et(){try{let e=localStorage.getItem(`quick_folder_recent_use_v2`)||localStorage.getItem(`quick_folder_recent_use_v1`)||`{}`,t=JSON.parse(e);return t&&typeof t==`object`?t:{}}catch{return{}}}function Dt(e){try{localStorage.setItem(`quick_folder_recent_use_v2`,JSON.stringify(e||{}))}catch{}}function Ot(e,t){return`${String(e||``)}::${L(t||`/`)}`}function resetArchiveSearch(){
 A.uiState.archiveSearchQuery='';
 document.getElementById('archiveSearchInput').value='';
 document.getElementById('archiveSearchCount').textContent='';
}
function kt(){let e=A.uiState.archiveSearchQuery;let n=Array.from(document.querySelectorAll(`#archiveSlots .slot-btn`)),r=0;n.forEach(t=>{let n=(t.querySelector(`.slot-name`)?.textContent||``).toLowerCase(),i=decodeURIComponent(t.dataset.name||``).toLowerCase(),a=decodeURIComponent(t.dataset.path||``).toLowerCase(),o=!e||t.dataset.path===undefined||n.includes(e)||i.includes(e)||a.includes(e);t.style.display=o?``:`none`,o&&(r+=1)}),ge(`archiveSearchCount`,r,n.length,e),requestAnimationFrame(At)}function At(){let e=document.getElementById(`archiveDrawer`),t=document.getElementById(`archiveSlots`);if(!e||!t)return;let n=t.scrollHeight-t.scrollTop>t.clientHeight+1;e.classList.toggle(`archive-has-more`,n)}async function jt(e,t){try{let n=L(e||`/`),r=Et();r[Ot(t||A.currentSource||``,n)]=Date.now(),Dt(r);let i=(A.quickFolders||[]).find(e=>L(e.path||`/`)===n&&String(e.source||``)===String(t||A.currentSource||``));if(!i||!i.id)return;let a={...i,last_used_at:new Date().toISOString()},{ok:o}=await F(await E(`/v1/folders/${encodeURIComponent(i.id)}`,{method:`PUT`,headers:{"Content-Type":`application/json`},body:JSON.stringify(a)}));o&&await Bt()}catch{}}function Mt(e,t,n,r){e===`group`?D.browse({sourceKey:r||``,directory:t}):Nt(t,n,r)}async function Nt(e,t,n){await D.select({sourceKey:n||``,directory:e})}function Pt(e){let t=A.quickFolders.find(t=>t.id===e);if(!t)return Q(`配置不存在`);document.getElementById(`newFolderName`).value=t.name||``,document.getElementById(`newFolderPath`).value=t.path||`/`,A.uiState.quickFolderSelectedPath=L(t.path||`/`),document.getElementById(`newFolderType`).value=t.type||`direct`;let n=document.getElementById(`quickFolderSource`);n&&t.source&&(n.value=encodeURIComponent(t.source)),A.uiState.quickFolderSource=t.source||decodeURIComponent(n.value||``),A.uiState.quickFolderPathSource=A.uiState.quickFolderSource,A.uiState.quickFolderPathNeedsSelection=!1,document.getElementById(`btnSaveFolder`).innerText=`保存修改`,document.getElementById(`btnCancelEditFolder`).style.display=`inline-block`,z(),A.editFolderId=e,A.editFolderIdx=A.quickFolders.findIndex(t=>t.id===e),En(`targetEditor`,`编辑收纳目标`)}function Ft(){Dn(`targetEditor`),A.uiState.quickFolderPathNeedsSelection=!1,document.getElementById(`newFolderName`).value=``,document.getElementById(`newFolderPath`).value=``,A.uiState.quickFolderSelectedPath=`/`,document.getElementById(`btnSaveFolder`).innerText=`添加目标`,document.getElementById(`btnCancelEditFolder`).style.display=`none`,z(),k=!1,A.editFolderId=null,A.editFolderIdx=-1}async function It(){let e=document.getElementById(`btnSaveFolder`);if(!e.disabled){e.disabled=!0;try{if(A.uiState.quickFolderPathNeedsSelection)return Q(`请先为新来源选择收纳路径`);let e=(document.getElementById(`newFolderName`).value||``).trim(),t=L(document.getElementById(`newFolderPath`).value||A.uiState.quickFolderSelectedPath),n=document.getElementById(`newFolderType`).value,r=document.getElementById(`quickFolderSource`),i=r?decodeURIComponent(r.value||``):A.currentSource||``;if(!e||!t||!i){document.getElementById(`folderFormStatus`).textContent=`请填写名称并选择来源和路径`,document.getElementById(e?`quickFolderSource`:`newFolderName`).focus();return}let a={id:A.editFolderId||void 0,name:e,path:t,icon:n===`group`?`folder-open`:`folder`,type:n,source:i};try{if(A.editFolderId){let{ok:e,body:t}=await F(await E(`/v1/folders/${encodeURIComponent(A.editFolderId)}`,{method:`PUT`,headers:{"Content-Type":`application/json`},body:JSON.stringify(a)}));if(!e){document.getElementById(`folderFormStatus`).textContent=I(t,`保存失败`);return}}else{let{ok:e,body:t}=await F(await E(`/v1/folders/item`,{method:`POST`,headers:{"Content-Type":`application/json`},body:JSON.stringify(a)}));if(!e){document.getElementById(`folderFormStatus`).textContent=I(t,`创建失败`);return}}await Bt(),X(),Ft(),k=!1,document.getElementById(`folderFormStatus`).textContent=``,Q(`收纳配置已保存`)}catch{Q(`网络错误`)}}finally{e.disabled=!1}}}function Lt(e){let t=A.sources[e],n=(t.selected_paths&&t.selected_paths.length?t.selected_paths:[t.root_path||`/`]).map(e=>L(e));document.getElementById(`accName`).value=t.name,document.getElementById(`accName`).disabled=!0,document.getElementById(`accUrl`).value=t.url,document.getElementById(`accDriver`).value=xe(t),document.getElementById(`accPath`).value=n[0]||L(t.root_path||`/`),document.getElementById(`accUser`).value=t.username||``,document.getElementById(`accUser`).placeholder=t.credentials_saved?`留空沿用已保存账号`:`账号`,document.getElementById(`accPass`).value=``,document.getElementById(`accPass`).placeholder=t.credentials_saved?`留空沿用已保存密码`:`密码`,document.getElementById(`accRandomEnabled`).checked=be(t),A.uiState.selectedPaths=n,Me(),document.getElementById(`btnSaveAccount`).innerText=`保存修改`,document.getElementById(`btnCancelEditAccount`).style.display=`inline-block`,A.editAccountIdx=e,En(`sourceEditor`,`编辑媒体来源`)}function Rt(){Dn(`sourceEditor`),document.getElementById(`accName`).disabled=!1,document.getElementById(`accName`).value=``,document.getElementById(`accUrl`).value=``,document.getElementById(`accPath`).value=`/`,document.getElementById(`accUser`).value=``,document.getElementById(`accPass`).value=``,document.getElementById(`accDriver`).value=`openlist`,document.getElementById(`accRandomEnabled`).checked=!0,document.getElementById(`btnSaveAccount`).innerText=`添加来源`,document.getElementById(`btnCancelEditAccount`).style.display=`none`,A.uiState.selectedPaths=[],Me(),k=!1,A.editAccountIdx=-1}async function zt(){let e=document.getElementById(`btnSaveAccount`);if(!e.disabled){e.disabled=!0;try{let e=Ae();if(!e.name||!e.url){document.getElementById(`sourceFormStatus`).textContent=`请填写来源名称和连接地址`,document.getElementById(e.name?`accUrl`:`accName`).focus();return}let t=L(document.getElementById(`accPath`).value.trim()||`/`),n=A.uiState.selectedPaths.length?A.uiState.selectedPaths.map(e=>L(e)):[t];(n[0]||`/`)!==t&&(n=[t]);let r={...e,root_path:t,selected_paths:n};try{let e=await E(`/v1/sources`,{method:`POST`,headers:{"Content-Type":`application/json`},body:JSON.stringify(r)});if(!e.ok){let t=await e.json().catch(()=>({}));document.getElementById(`sourceFormStatus`).textContent=I(t,`保存失败`);return}await Gt(),X(),k=!1,document.getElementById(`sourceFormStatus`).textContent=``,Q(`来源已保存，正在刷新`),Rt()}catch{Q(`网络错误`)}}finally{e.disabled=!1}}}function X(){Cn();document.getElementById(`accountList`).innerHTML=A.sources.map((e,t)=>`
                <div class="account-item">
                    <div class="account-main">
                        <div class="account-name">${P(e.name||``)}<span class="account-random-tag ${be(e)?`account-random-on`:`account-random-off`}">${be(e)?`随机开`:`随机关`}</span></div>
                        <div class="account-url">[${P(xe(e).toUpperCase())}] ${P(e.url||``)}</div>
                        <div class="account-url">${{online:`连接可用`,degraded:`部分异常，保留上次目录`,offline:`暂不可用，保留上次目录`,unknown:`等待检查`}[(e.health||{}).status]||`等待检查`}</div>
                    </div>
                    <div class="account-actions">
                        <button type="button" class="account-btn account-btn-edit" data-action="settings-account-edit" data-index="${t}">编辑</button>
                        <button type="button" class="account-btn account-btn-del" data-action="settings-account-del" data-name="${encodeURIComponent(e.name||``)}">删除</button>
                    </div>
                </div>`).join(``)||`<div style="text-align:center;color:#777;padding:8px 0;font-size:12px;">暂无账号</div>`;let t=A.uiState.quickFolderSearchQuery,n=he(A.quickFolders,t,e=>`${e.name||``} ${e.path||``} ${e.type||``}`);ge(`quickFolderSearchCount`,n.length,A.quickFolders.length,t),document.getElementById(`quickFolderList`).innerHTML=n.map(e=>{let t=encodeURIComponent(e.id||``);return`
                <div class="target-row" style="display:flex;justify-content:space-between;background:#222;padding:8px;border-radius:6px;margin-bottom:5px;font-size:12px;align-items:center;" data-folder-id="${t}">
                    <div style="display:flex;flex-direction:column;gap:4px;min-width:0;">
                        <div style="display:flex;align-items:center;gap:5px;">${Ze(e.type,`icon`)}<span style="font-weight:bold;">${P(e.name||``)}</span>${e.type===`group`?`<span style="font-size:9px;background:#333;padding:2px 4px;">组</span>`:``}</div>
                        <div style="font-size:10px;color:#8a8a8a;word-break:break-all;">${P(e.path||``)}</div>
                        <div style="font-size:10px;color:#6e6e6e;">来源: ${P(e.source||`未指定`)}</div>
                    </div>
                    <div style="display:flex;gap:6px;align-items:center;" data-stop-propagation="1">
                        <button type="button" class="account-btn" data-action="settings-folder-edit" data-id="${t}">编辑</button><details class="target-more"><summary>更多</summary><div><button type="button" class="account-btn btn-muted-soft" style="padding:4px 8px;" data-action="settings-folder-toggle" data-id="${t}" data-stop-propagation="1">${e.enabled===!1?`启用`:`停用`}</button>
                        <button type="button" class="account-btn btn-muted-soft" style="padding:4px 8px;" data-action="settings-folder-copy-path" data-id="${t}" data-stop-propagation="1">复制路径</button>
                        <button type="button" class="account-btn account-btn-del" style="padding:4px 8px;" data-action="settings-folder-del" data-id="${t}" data-stop-propagation="1">移除配置</button>
                        <button type="button" class="account-btn btn-danger-soft" style="padding:4px 8px;" data-action="settings-folder-del-target" data-id="${t}" data-stop-propagation="1">删除空目录</button></div></details>
                    </div>
                </div>`}).join(``)||(t?`<div style="text-align:center;color:#777;padding:8px 0;font-size:12px;">没有匹配目标</div>`:``);let r=document.getElementById(`quickFolderSource`);if(r){r.innerHTML=A.sources.map(e=>`<option value="${encodeURIComponent(e.name||``)}">${P(e.name||``)}</option>`).join(``);let e=A.uiState.quickFolderSource||A.currentSource||A.sources[0]&&A.sources[0].name||``;r.value=encodeURIComponent(e),A.uiState.quickFolderSource=decodeURIComponent(r.value||encodeURIComponent(e)),A.uiState.quickFolderPathSource||(A.uiState.quickFolderPathSource=A.uiState.quickFolderSource)}z(),ye()}async function Bt(){try{let e=await E(`/v1/folders`),t=await e.json();if(!e.ok)throw Error(I(t,`收纳配置读取失败`));A.quickFolders=s(t),X()}catch(e){throw Q(`读取收纳配置失败`),e}}async function Vt(e){let t=A.quickFolders.find(t=>t.id===e);if(!t)return Q(`配置不存在`);let n=t.enabled===!1,r={...t,enabled:n};try{let{ok:t,body:i}=await F(await E(`/v1/folders/${encodeURIComponent(e)}`,{method:`PUT`,headers:{"Content-Type":`application/json`},body:JSON.stringify(r)}));if(!t)return Q(I(i,`更新失败`));await Bt(),Q(n?`已启用收纳项`:`已停用收纳项`)}catch{Q(`网络错误`)}}async function Ht(e){let t=A.quickFolders.find(t=>t.id===e);if(!t)return Q(`配置不存在`);let n=t.path||``;if(!n)return Q(`路径为空`);try{if(navigator.clipboard&&navigator.clipboard.writeText)return await navigator.clipboard.writeText(n),Q(`路径已复制`)}catch{}try{let e=document.createElement(`textarea`);e.value=n,e.setAttribute(`readonly`,`readonly`),e.style.position=`fixed`,e.style.opacity=`0`,e.style.pointerEvents=`none`,document.body.appendChild(e),e.focus(),e.select();let t=document.execCommand(`copy`);document.body.removeChild(e),Q(t?`路径已复制`:`复制失败，请手动复制`)}catch{Q(`复制失败，请手动复制`)}}async function Ut(e){let t=A.quickFolders.find(t=>t.id===e);if(!t)return Q(`配置不存在`);if(confirm(`删除收纳配置「${t.name}」?
仅删除配置，不删除真实目录。`))try{let{ok:t,body:n}=await F(await E(`/v1/folders/${encodeURIComponent(e)}`,{method:`DELETE`}));if(!t)return Q(I(n,`删除配置失败`));await Bt(),A.editFolderId===e&&Ft(),Q(`配置已删除`)}catch{Q(`网络错误`)}}async function Wt(e){let t=A.quickFolders.find(t=>t.id===e);if(!t)return Q(`配置不存在`);let n=t.source||``;if(!n)return Q(`缺少来源，无法删除真实目录`);try{let e=await E(`/v1/browse?source=${encodeURIComponent(n)}&path=${encodeURIComponent(t.path)}&unfiltered=true`);if(e.ok){let t=await e.json();if(Array.isArray(t)&&t.length>0)return Q(`目录非空（${t.length}项），请先清空后再删目录`)}}catch{}if(confirm(`删除真实目录「${t.path}」?
此操作会影响实际存储，且仅允许删除空目录。`))try{let{ok:e,body:r}=await F(await E(`/v1/folders-target`,{method:`DELETE`,headers:{"Content-Type":`application/json`},body:JSON.stringify({source:n,path:t.path})}));if(!e)return Q(I(r,`删除真实目录失败`));Q(`真实目录已删除`)}catch{Q(`网络错误`)}}async function Gt(){let e=await E(`/v1/sources`),t=await e.json();if(!e.ok)throw Error(I(t,`来源配置读取失败`));A.sources=s(t)}async function Kt(e){if(!e)return Q(`账号名为空`);if(confirm(`删除账号「${e}」?`))try{let t=await E(`/v1/sources/${encodeURIComponent(e)}`,{method:`DELETE`}),n=await t.json().catch(()=>({}));if(!t.ok||n.status!==`success`)return Q(I(n,`删除失败`));await Gt(),X(),A.editAccountIdx>=0&&!A.sources[A.editAccountIdx]&&Rt(),Q(`已删除，正在自动刷新...`)}catch{Q(`删除失败`)}}function qt(){A.isMuted=!A.isMuted,A.dp&&A.dp.video&&(A.dp.video.muted=A.isMuted);let e=document.getElementById(`volIcon`),t=e&&e.querySelector(`use`);t&&(A.isMuted?(t.setAttribute(`href`,`#i-volume-mute`),Q(`已静音`)):(t.setAttribute(`href`,`#i-volume-up`),Q(`已开启声音`)))}function Jt(){document.fullscreenElement?document.exitFullscreen&&document.exitFullscreen():document.documentElement.requestFullscreen()}async function Yt(){if(A.uiState.reloadPolling)return;A.uiState.reloadPolling=!0;let e=document.getElementById(`reloadIcon`);e?.classList.add(`icon-spin`);let t=document.getElementById(`reloadStatus`);t.textContent=`正在加入刷新队列…`;try{await w.post(`/v1/reload`,{});let e=!1;for(let n=0;n<180;n++){let r=await w.request(`/v1/reload/status`);if(t.textContent=`${r.progress_detail||r.progress_stage||`刷新中`} · ${Math.round(r.progress_percent||0)}%`,n>0&&!r.is_refreshing&&!r.queue_size){t.textContent=r.last_error?`部分来源刷新失败：`+r.last_error:`刷新完成 · `+new Date().toLocaleTimeString(),e=!0;break}await new Promise(e=>setTimeout(e,2e3))}e||(t.textContent=`刷新仍在后台进行，可稍后再次查看`),await Gt(),cn()}catch(e){t.textContent=`刷新状态读取失败：`+e.message}finally{A.uiState.reloadPolling=!1,e?.classList.remove(`icon-spin`)}}function Xt(){Q(document.getElementById(`player`).classList.toggle(`fit-width`)?`填满画面（可能裁切）`:`完整画面`)}function Zt(){let e=A.videoStack[A.currentIndex];if(e?.download_url&&confirm(`下载文件：`+(e.name||e.raw_path)+`？`)){let t=document.createElement(`a`);t.href=e.download_url,t.click(),Q(`开始下载...`)}}async function Qt(){let e=A.videoStack[A.currentIndex];if(!e)return;let t={sourceKey:e.source,path:e.raw_path};confirm(`删除文件：`+(e.name||e.raw_path)+`？`)&&await Tn(t)}function $t(){clearTimeout(j),j=setTimeout(()=>{!A.isImagePaused&&!D?.draft&&W(!0)},5e3)}async function en(e,t){if(A.playMode===`random`&&e===A.mediaState.requestToken&&t===A.currentIndex&&!A.mediaState.preloadInFlight){A.mediaState.preloadInFlight=!0;try{let n=await E(`/v1/get_video`);if(!n.ok)return;let r=await n.json();if(e!==A.mediaState.requestToken||t!==A.currentIndex||(A.videoStack.push(r),await ot(r),e!==A.mediaState.requestToken)||t!==A.currentIndex)return}catch{}finally{A.mediaState.preloadInFlight=!1}}}function tn(){return A.dp&&typeof A.dp.playbackRate==`number`?A.dp.playbackRate:A.dp&&A.dp.video&&Number.isFinite(A.dp.video.playbackRate)?A.dp.video.playbackRate:1}function nn(e){if(!(!Number.isFinite(e)||e<=0)){if(A.dp&&`playbackRate`in A.dp)try{A.dp.playbackRate=e}catch{}if(A.dp&&A.dp.video)try{A.dp.video.playbackRate=e}catch{}else if(A.dp&&typeof A.dp.speed==`function`)try{A.dp.speed(e)}catch{}}}function rn(){ue&&=(clearTimeout(ue),null)}function Z(e=``){if(rn(),!A.fastRate.active)return;let t=A.fastRate.previousRate||1;A.fastRate.active=!1,A.fastRate.pointerId=null,nn(t)}function an(){let e=document.getElementById(`click-layer`);if(!e)return;let t=(e=null)=>{A.dp&&A.dp.video&&!A.dp.video.paused&&!A.isSeeking&&(A.fastRate.previousRate=tn(),A.fastRate.pointerId=e,A.fastRate.active=!0,nn(3),Q(`3x`))},n=(e,n=null)=>{A.isSeeking||(ce=e,le=Date.now(),Z(`new-press`),ue=setTimeout(()=>t(n),500))},r=e=>{Math.abs(e-ce)>10&&rn()},i=e=>{let t=A.fastRate.active;if(Z(`finish-press`),t||A.isSeeking)return;let n=ce-e,r=Date.now()-le;if(r<300&&Math.abs(n)>50)W(n>0);else if(r<300&&Math.abs(n)<10){let e=A.videoStack[A.currentIndex];e&&e.type===`image`?(A.isImagePaused=!A.isImagePaused,A.isImagePaused?clearTimeout(j):$t()):A.dp&&S(A.dp)}};window.PointerEvent!==void 0&&(e.addEventListener(`pointerdown`,t=>{if(!A.isSeeking&&(t.preventDefault(),n(t.clientY,t.pointerId),e.setPointerCapture))try{e.setPointerCapture(t.pointerId)}catch{}},{passive:!1}),e.addEventListener(`pointermove`,e=>{(A.fastRate.pointerId===null||e.pointerId===A.fastRate.pointerId)&&(e.preventDefault(),r(e.clientY))},{passive:!1}),e.addEventListener(`pointerup`,t=>{if(A.fastRate.pointerId===null||t.pointerId===A.fastRate.pointerId){if(e.releasePointerCapture)try{e.releasePointerCapture(t.pointerId)}catch{}i(t.clientY)}}),e.addEventListener(`pointercancel`,()=>Z(`pointercancel`)),e.addEventListener(`lostpointercapture`,()=>Z(`lostpointercapture`))),e.addEventListener(`touchstart`,e=>{window.PointerEvent===void 0&&e.touches&&e.touches[0]&&!A.isSeeking&&(e.preventDefault(),n(e.touches[0].clientY))},{passive:!1}),e.addEventListener(`touchmove`,e=>{window.PointerEvent===void 0&&e.touches&&e.touches[0]&&(e.preventDefault(),r(e.touches[0].clientY))},{passive:!1}),e.addEventListener(`touchend`,e=>{if(window.PointerEvent!==void 0)return;let t=e.changedTouches&&e.changedTouches[0];i(t?t.clientY:ce)}),e.addEventListener(`touchcancel`,()=>Z(`touchcancel`)),document.addEventListener(`visibilitychange`,()=>{document.hidden&&Z(`visibilitychange`)}),window.addEventListener(`pagehide`,()=>Z(`pagehide`)),window.addEventListener(`blur`,()=>Z(`blur`))}function on(){window.addEventListener(`keydown`,e=>{e.defaultPrevented||A.currentTab!==`play`||te(e.target)||[`Space`,`ArrowUp`,`ArrowDown`].includes(e.code)&&(e.preventDefault(),e.code===`Space`&&(A.dp?S(A.dp):A.isImagePaused=!A.isImagePaused),e.code===`ArrowUp`&&W(!1),e.code===`ArrowDown`&&W(!0))})}function sn(){let e=document.getElementById(`progressBar`),t=e.querySelector(`.progress-bg`),n=document.getElementById(`progressCurrent`),r=!1,i=null,a=null,o=0,s=0,c=()=>(t||e).getBoundingClientRect(),l=e=>{let t=c();return e>=t.left&&e<=t.right},u=e=>{document.body.classList.toggle(`seeking-active`,e)},d=e=>{Date.now()-o>1e3&&(Q(e),o=Date.now())},f=()=>{if(!A.dp||!A.dp.video)return!1;if(A.mediaState.disableSeekReason)return d(A.mediaState.disableSeekReason),!1;let e=A.dp.video.duration;return!Number.isFinite(e)||e<=0?(d(`视频还在加载元数据，请稍后拖动`),!1):!0},p=e=>{let t=c();return t.width?Math.max(0,Math.min(1,(e-t.left)/t.width)):0},m=e=>{let t=p(e);a=t,n.style.width=`${t*100}%`},h=()=>{if(a===null)return;if(!f()||A.mediaState.seekInFlight){a=null;return}let e=A.dp&&A.dp.video;if(!e){a=null;return}let t=A.dp.video.duration,n=Math.max(0,t-.05),r=Math.min(n,Math.max(0,t*a)),i=!e.paused;a=null,A.mediaState.seekInFlight=!0,A.mediaState.lastSeekAt=Date.now(),M(!0);let o=!1,s=null,c=null,l=null,u=null,p=null,m=()=>{s&&clearTimeout(s),c&&e.removeEventListener(`seeked`,c),l&&e.removeEventListener(`playing`,l),u&&e.removeEventListener(`error`,u),p&&e.removeEventListener(`canplay`,p),s=null,c=null,l=null,u=null,p=null},h=t=>{o||(o=!0,m(),A.mediaState.seekInFlight=!1,t||d(`定位较慢，请稍后重试`),i&&Promise.resolve(e.play()).catch(()=>{}))};c=()=>h(!0),l=()=>h(!0),p=()=>{Math.abs(e.currentTime-r)<=1&&h(!0)},u=()=>h(!1),e.addEventListener(`seeked`,c,{once:!0}),e.addEventListener(`playing`,l,{once:!0}),e.addEventListener(`canplay`,p,{once:!0}),e.addEventListener(`error`,u,{once:!0}),s=setTimeout(()=>h(!1),2600);try{e.currentTime=r}catch{h(!1)}},g=(t,n=null,a=!1)=>!a&&!l(t)||!f()?!1:(Z(`seek-start`),r=!0,A.isSeeking=!0,i=n,e.classList.add(`dragging`),u(!0),m(t),!0),_=(t=null)=>{r&&(typeof t==`number`&&m(t),s=Date.now(),r=!1,A.isSeeking=!1,i=null,e.classList.remove(`dragging`),u(!1),h())},v=()=>{r=!1,A.isSeeking=!1,i=null,a=null,e.classList.remove(`dragging`),u(!1)},y=()=>v();if(e.addEventListener(`click`,e=>{Date.now()-s<350?(e.preventDefault(),e.stopPropagation()):l(e.clientX)&&(e.preventDefault(),e.stopPropagation(),!r&&(m(e.clientX),h()))}),window.PointerEvent!==void 0){e.addEventListener(`pointerdown`,t=>{if(l(t.clientX)&&(t.preventDefault(),t.stopPropagation(),g(t.clientX,t.pointerId),r&&e.setPointerCapture))try{e.setPointerCapture(t.pointerId)}catch{}},{passive:!1}),window.addEventListener(`pointermove`,e=>{r&&(i===null||e.pointerId===i)&&(e.preventDefault(),e.stopPropagation(),m(e.clientX))},{passive:!1});let t=t=>{if(r&&!(i!==null&&t&&t.pointerId!==void 0&&t.pointerId!==i)){if(t&&(t.preventDefault(),t.stopPropagation()),e.releasePointerCapture&&i!==null)try{e.releasePointerCapture(i)}catch{}_(t&&typeof t.clientX==`number`?t.clientX:null)}},n=e=>{r&&(i!==null&&e&&e.pointerId!==void 0&&e.pointerId!==i||(e&&(e.preventDefault(),e.stopPropagation()),v()))};window.addEventListener(`pointerup`,t),window.addEventListener(`pointercancel`,n),e.addEventListener(`lostpointercapture`,n),document.addEventListener(`visibilitychange`,()=>{document.hidden&&y()}),window.addEventListener(`pagehide`,y),window.addEventListener(`blur`,y)}else e.addEventListener(`mousedown`,e=>{l(e.clientX)&&(e.preventDefault(),e.stopPropagation(),g(e.clientX))}),window.addEventListener(`mousemove`,e=>{r&&(e.preventDefault(),e.stopPropagation(),m(e.clientX))},{passive:!1}),window.addEventListener(`mouseup`,e=>{r&&(e.preventDefault(),e.stopPropagation(),_(e.clientX))},{passive:!1}),e.addEventListener(`touchstart`,e=>{e.touches&&e.touches[0]&&l(e.touches[0].clientX)&&(e.preventDefault(),e.stopPropagation(),g(e.touches[0].clientX))},{passive:!1}),e.addEventListener(`touchmove`,e=>{r&&e.touches&&e.touches[0]&&(e.preventDefault(),e.stopPropagation(),m(e.touches[0].clientX))},{passive:!1}),e.addEventListener(`touchend`,e=>{r&&(e.preventDefault(),e.stopPropagation(),_())},{passive:!1}),e.addEventListener(`touchcancel`,e=>{r&&(e.preventDefault(),e.stopPropagation(),v())},{passive:!1}),document.addEventListener(`visibilitychange`,()=>{document.hidden&&y()}),window.addEventListener(`pagehide`,y),window.addEventListener(`blur`,y)}function cn(){document.getElementById(`sourceTabs`).innerHTML=A.sources.map(e=>`<div class="source-chip ${e.name===A.currentSource?`active`:``}" data-action="change-source" data-source="${encodeURIComponent(e.name||``)}">${P(e.name||``)}</div>`).join(``),ye()}function ln(e){A.currentSource=e;let t=A.sources.find(t=>t.name===e),n=t&&t.selected_paths&&t.selected_paths.length?t.selected_paths[0]:t&&t.root_path?t.root_path:`/`;A.currentPath=n,cn(),_t(n),J(e,n)}function un(e){return/\.(jpg|jpeg|png|gif|webp|bmp)(\?|$)/i.test(String(e||``))}function dn(e){return H.isPlayableVideoItem?H.isPlayableVideoItem(e):e&&!e.is_dir&&/\.(mp4|mkv|mov|avi|flv|webm|m3u8|ts|wmv|m2ts)(\?|$)/i.test(String(e.name||e.path||``))}function fn(e){return(A.currentFileList||[]).find(t=>L(t.path||``)===L(e||``))||null}function pn(e,t){let n=t||e?.path||``,r=encodeURIComponent(n),i=e?.type===`image`||un(e?.name||n)?`image`:e?.type||`video`,a={url:`/v1/stream?source=${encodeURIComponent(A.currentSource)}&path=${r}`,download_url:`/v1/download?source=${encodeURIComponent(A.currentSource)}&path=${r}`,source:A.currentSource,raw_path:n,type:i,name:e?.name||n.split(`/`).pop()||``,img_url:e?.thumb||``};return i!==`image`&&(a.transcode_url=`/v1/transcode?source=${encodeURIComponent(A.currentSource)}&path=${r}`,a.hls_url=`/v1/hls/playlist?source=${encodeURIComponent(A.currentSource)}&path=${r}`),a}function mn(e,t){if(t){A.currentPath=e,J(A.currentSource,e);return}let n=fn(e),r=pn(n,e);if(r.type!==`image`&&!dn(n||r))return Q(`不支持的媒体类型`);A.abortController.browseFile&&A.abortController.browseFile.abort(),A.abortController.loadNextVideo&&A.abortController.loadNextVideo.abort(),De(),G(),A.playMode=`file`,A.videoStack=[r],A.currentIndex=0,N(),U(`play`),K(r)}function hn(){let e=L(A.currentPath||`/`);if(e===`/`){_t(`/`);return}let t=e.split(`/`).filter(Boolean);t.pop();let n=t.length?`/`+t.join(`/`):`/`;A.currentPath=n,_t(n),J(A.currentSource,n)}function gn(){if(!A.currentFileList)return;let e=A.currentFileList.filter(e=>!e.is_dir&&(e.type===`image`||un(e.name||e.path)||dn(e))).map(e=>pn(e,e.path));if(e.length===0)return Q(`当前目录无可播放媒体`);let t=e.filter(e=>e.type===`image`).length,n=e.length-t,r=t===0?`播放 ${n} 个视频`:n===0?`播放 ${t} 张图片`:`播放 ${e.length} 项（${n} 视频 / ${t} 图片）`;De(),G(),A.playMode=`folder`,A.videoStack=e,A.currentIndex=0,N(),U(`play`),K(e[0]),Q(r)}var _n=null;function Q(e,t=`info`){let n=document.getElementById(`toast`);n.textContent=e,n.style.opacity=1,_n&&clearTimeout(_n),_n=setTimeout(()=>{n.style.opacity=0,_n=null},2e3)}function $(){return A.uiState.pickerSelectedPaths||(A.uiState.pickerSelectedPaths=[])}function vn(){return innerWidth>=1280&&A.currentTab===`play`&&document.body.classList.contains(`workspace`)}function yn(){let e=new URL(location.href);e.searchParams.set(`view`,A.currentTab),A.currentSource&&(e.searchParams.set(`source`,A.currentSource),e.searchParams.set(`path`,A.currentPath||`/`)),e.href!==location.href&&history.pushState(null,``,e)}function bn(e){let t=document.getElementById(`playbackError`);t.hidden=!1,document.getElementById(`playbackErrorText`).textContent=e}function xn(){document.getElementById(`playbackError`).hidden=!0}function Sn(){se=!0,document.addEventListener(`configerror`,e=>{let t=e.detail.kind===`sources`,n=document.getElementById(t?`sourceFormStatus`:`folderFormStatus`);document.getElementById(t?`sourceEditor`:`targetEditor`).hidden&&document.getElementById(t?`page-settings`:`page-archive`).prepend(n),n.textContent=e.detail.message}),document.addEventListener(`appnotice`,e=>Q(e.detail)),D=new ne(w,{origin:()=>A.videoStack[A.currentIndex],folders:()=>A.quickFolders,pause:()=>{let e=A.isImagePaused;return clearTimeout(j),A.isImagePaused=!0,()=>{A.isImagePaused=e,!e&&A.videoStack[A.currentIndex]?.type===`image`&&$t()}},confirmed:e=>{document.dispatchEvent(new CustomEvent(`operationconfirmed`,{detail:e}))},notify:Q}),C(w),document.addEventListener('operationconfirmed',feedbackConfirmed),document.getElementById(`folderPicker`).addEventListener(`dialogcancel`,B),document.getElementById(`targetEditor`).addEventListener(`dialogcancel`,Ft),document.getElementById(`sourceEditor`).addEventListener(`dialogcancel`,Rt),document.getElementById(`fileContextMenu`).addEventListener(`dialogcancel`,Y),document.getElementById(`retryConfig`).onclick=()=>location.reload(),document.getElementById(`playbackRetry`).onclick=()=>retryPlayback(),document.getElementById(`workspaceToggle`).onclick=()=>{document.body.classList.toggle(`workspace`),J(A.currentSource,A.currentPath)},document.getElementById(`libraryRetry`).onclick=()=>J(A.currentSource,A.currentPath,{refresh:!0}),document.getElementById(`fileList`).addEventListener(`scroll`,()=>{A.uiState.lastFileListScrollTop=document.getElementById(`fileList`).scrollTop,!oe&&(oe=!0,requestAnimationFrame(()=>{oe=!1,q(!1)}))},{passive:!0}),document.getElementById(`fileList`).addEventListener(`keydown`,e=>{let t=e.target.closest(`.file-item`);t&&[`Enter`,` `].includes(e.key)&&(e.preventDefault(),t.click())}),document.querySelectorAll(`.config-editor input,.config-editor select`).forEach(e=>e.addEventListener(`input`,()=>{k=!0})),window.addEventListener(`beforeunload`,e=>{(k||D.busy)&&(e.preventDefault(),e.returnValue=``)}),window.addEventListener(`popstate`,()=>{let e=new URLSearchParams(location.search);U(e.get(`view`)||`play`),e.get(`source`)&&J(e.get(`source`),e.get(`path`)||`/`)}),window.addEventListener(`resize`,()=>q(!0)),document.getElementById(`progressBar`).addEventListener(`keydown`,e=>{let t=A.dp?.video;if(!t||!Number.isFinite(t.duration))return;let n=e.key===`ArrowLeft`?-5:e.key===`ArrowRight`?5:0;(n||[`Home`,`End`].includes(e.key))&&(e.preventDefault(),e.stopPropagation(),t.currentTime=e.key===`Home`?0:e.key===`End`?Math.max(0,t.duration-.1):Math.min(t.duration,Math.max(0,t.currentTime+n)))}),document.body.classList.toggle(`compact-layout`,new URLSearchParams(location.search).get(`layout`)===`compact`||location.pathname===`/compat`),window.TikplayerApp={state:A,openArchiveDrawer:wt,closeArchiveDrawer:Tt,browseFile:J,loadPickerDirs:Pe,switchTab:U,renderFileList:q,archive:D}}function Cn(){let e=document.getElementById(`workspaceTargets`);if(e){e.replaceChildren();for(let t of A.quickFolders.filter(e=>e.enabled!==!1)){let n=document.createElement(`button`);n.type=`button`;let r=document.createElement(`span`);r.textContent=t.name;let i=document.createElement(`small`);i.textContent=(t.source||`需要选择来源`)+` · `+t.path,n.append(r,i),n.disabled=!t.source,n.onclick=()=>{wt(`root`),D.draft&&(t.type===`group`?D.browse({sourceKey:t.source,directory:t.path}):D.select({sourceKey:t.source,directory:t.path}))},e.append(n)}}}window.TikplayerHasUnsavedWork=()=>k||D?.busy;var wn=new Set;async function Tn(e){let n=JSON.stringify(e);if(!wn.has(n)){wn.add(n);Q('正在删除…');try{let n=await w.post(`/v1/operations/prepare`,{kind:`delete`,origin:e});if(!n.allowed)return Q(n.message||`此文件暂不能删除`);let r=await p(w,{operationId:t(),kind:`delete`,origin:e,configRevision:n.configRevision});Q(r.status==='confirmed'?'已删除':r.status==='failed'||r.status==='blocked'?(r.message||'删除失败，原媒体保留'):'正在删除，完成后自动播放下一项…'),r.status===`confirmed`&&document.dispatchEvent(new CustomEvent(`operationconfirmed`,{detail:r}))}catch(e){Q(e.status>=400&&e.status<500?`删除未提交：`+e.message:`删除结果待核实，请到收纳任务区查看`)}finally{wn.delete(n)}}}function En(e,t){let n=document.getElementById(e);document.body.append(n);let r=document.getElementById(e===`targetEditor`?`folderFormStatus`:`sourceFormStatus`);n.insertBefore(r,n.querySelector(`h2`).nextSibling),document.getElementById(e===`targetEditor`?`btnCancelEditFolder`:`btnCancelEditAccount`).style.display=`inline-flex`,n.hidden=!1,document.getElementById(`editorBackdrop`).hidden=!1,y(n,t)}function Dn(e){let t=document.getElementById(e);t&&(t.hidden=!0,b(t),[...document.querySelectorAll(`.config-editor`)].some(e=>!e.hidden)||(document.getElementById(`editorBackdrop`).hidden=!0))}function On(){if(!A.configReady)return Q(`请先重新读取配置`);Ft();let e=R();A.uiState.quickFolderPathNeedsSelection=!0,e&&(document.getElementById(`newFolderPath`).value=e.root_path,A.uiState.quickFolderPathSource=e.name,z()),En(`targetEditor`,`添加收纳目标`)}function kn(){if(!A.configReady)return Q(`请先重新读取配置`);Rt(),En(`sourceEditor`,`添加媒体来源`)}var An=window;function jn(e){document.dispatchEvent(new CustomEvent(`appnotice`,{detail:e}))}function Mn(e,t,n){let r=document.createElement(`div`);r.className=`update-banner`,r.setAttribute(`role`,`status`);let i=document.createElement(`span`);i.textContent=e;let a=document.createElement(`button`);a.type=`button`,a.textContent=t,a.onclick=n;let o=document.createElement(`button`);return o.type=`button`,o.textContent=`稍后`,o.onclick=()=>r.remove(),r.append(i,a,o),document.body.append(r),r}if(window.isSecureContext&&`serviceWorker`in navigator){let e=!1;navigator.serviceWorker.addEventListener(`controllerchange`,()=>{e||An.TikplayerHasUnsavedWork?.()||(e=!0,location.reload())}),window.addEventListener(`load`,()=>{navigator.serviceWorker.register(`/sw.js`,{updateViaCache:`none`}).then(e=>{let t=e=>{e&&navigator.serviceWorker.controller&&Mn(`有新版本可用，当前操作完成后更新。`,`更新页面`,()=>{An.TikplayerHasUnsavedWork?.()?jn(`请先保存或取消当前修改`):e.postMessage({action:`SKIP_WAITING`})})};t(e.waiting),e.addEventListener(`updatefound`,()=>{let n=e.installing;n?.addEventListener(`statechange`,()=>{n.state===`installed`&&t(n)})}),e.update()}).catch(()=>jn(`离线壳暂不可用，当前页面仍可在线使用`))}),window.addEventListener(`beforeinstallprompt`,e=>{e.preventDefault();let t=e,n=Mn(`可将Tikplayer添加到主屏幕。`,`安装`,()=>{t.prompt().then(()=>t.userChoice).finally(()=>n.remove())})})}window.addEventListener(`offline`,()=>jn(`网络已断开，媒体播放需要联网`)),window.addEventListener(`online`,()=>jn(`网络已恢复`));
const feedbackHandled=new Set();
function feedbackConfirmed(e){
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
}
document.addEventListener('operationprogress',e=>{
 const op=e.detail;
 if(op.status==='confirmed'||op.status==='failed'||op.status==='blocked')return;
 const message=op.status==='unknown'?'连接暂时中断，正在核实结果…':op.kind==='delete'?'正在删除…':'正在移动，完成后自动播放下一项…';
 if(D?.draft?.operationId===op.operationId)D.status(message);
});
