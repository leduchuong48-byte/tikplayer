const active = new Set(['prepared','submitting','submitted','running','verifying','pending','unknown']);
export function isTerminal(operation) { return !active.has(operation.status); }
export function retireMedia(state, origin) {
 const matches = media => media?.source === origin.sourceKey && media?.raw_path === origin.path;
 const remove = playback => {
  if (!Array.isArray(playback?.videoStack)) return false;
  const current = playback.currentIndex;
  const removedCurrent = matches(playback.videoStack[current]);
  playback.currentIndex = playback.videoStack.slice(0,current+1).filter(media => !matches(media)).length-1;
  playback.videoStack = playback.videoStack.filter(media => !matches(media));
  return removedCurrent;
 };
 const advance = remove(state);
 if (state.randomPlaybackSnapshot) remove(state.randomPlaybackSnapshot);
 return advance;
}
export async function followOperation(api, initial, options = {}) {
 const now = options.now || Date.now;
 const sleep = options.sleep || (ms => new Promise(resolve => setTimeout(resolve,ms)));
 const started = now();
 const foregroundMs = options.foregroundMs ?? 5000;
 let result = initial;
 const progress = () => options.onProgress?.(result);
 const read = async () => {
  try { result = await api.request(`/v1/operations/${encodeURIComponent(initial.operationId)}`); }
  catch { result = {...result,status:'unknown',message:'连接暂时中断，正在核实结果…'}; }
  progress();
 };
 progress();
 while (!isTerminal(result) && now()-started < foregroundMs) {
  await sleep(250);
  await read();
 }
 if (!isTerminal(result)) {
  // Continue querying this ID. Never repeat the mutation after a lost response.
  const background = async () => {
   while (!isTerminal(result)) {
    await sleep(now()-started < 60000 ? 1000 : 10000);
    await read();
   }
   options.onBackgroundResult?.(result);
  };
  void background();
 }
 return result;
}
