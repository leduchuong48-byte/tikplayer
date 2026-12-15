(function attachUiPolicy(globalScope, factory) {
  const api = factory();

  if (typeof module === 'object' && module.exports) {
    module.exports = api;
  }

  if (globalScope && typeof globalScope === 'object') {
    globalScope.UiPolicy = api;
  }
})(typeof globalThis !== 'undefined' ? globalThis : this, function buildUiPolicy() {
  const FILE_RENDER_BATCH_SIZE = 100;

  function nextRenderLimit(currentLimit, total, batchSize = FILE_RENDER_BATCH_SIZE) {
    const current = Math.max(0, Number(currentLimit || 0));
    const size = Math.max(1, Number(batchSize || FILE_RENDER_BATCH_SIZE));
    const max = Math.max(0, Number(total || 0));
    return Math.min(max, current + size);
  }

  function folderIconId(type) {
    return String(type || '') === 'group' ? 'i-folder-open' : 'i-folder';
  }

  return {
    FILE_RENDER_BATCH_SIZE,
    folderIconId,
    nextRenderLimit,
  };
});
