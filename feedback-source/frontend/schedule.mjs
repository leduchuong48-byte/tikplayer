export function prioritize(plan, suggestion, manual, cached) {
  if (manual || cached || !plan.includes(suggestion)) return plan;
  return [
    suggestion,
    ...plan.filter(
      (route) =>
        route !== suggestion && !(suggestion === "hls" && route === "direct"),
    ),
  ];
}
export const canCache = (reason) =>
  ["video_error_3", "video_error_4", "no_video_frames"].includes(reason);
export const operations = new Map();
export function remember(op) {
  if (op.origin && op.operationId) operations.set(op.operationId, { ...op });
}
export function pendingFor(media) {
  return [...operations.values()].find(
    (op) =>
      op.origin.sourceKey === media?.source &&
      op.origin.path === media?.raw_path,
  );
}
export function finish(op) {
  if (!["confirmed", "blocked", "failed"].includes(op.status)) return;
  const item = operations.get(op.operationId);
  operations.delete(op.operationId);
  return item;
}
