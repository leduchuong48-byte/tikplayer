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