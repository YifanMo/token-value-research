const el=id=>document.getElementById(id);
const tabs=[el('fund-tab'),el('chain-tab')];
let research, loading, active;
async function route(){
  const hash=location.hash;
  const chain=/^#buybacks(?:\/|$)/.test(hash);
  active=chain?1:0;
  tabs.forEach((tab,index)=>{
    tab.setAttribute('aria-selected',String(index===active));
    tab.tabIndex=index===active?0:-1;
    el(tab.getAttribute('aria-controls')).hidden=index!==active;
  });
  el('snapshot-date').hidden=chain;
  el('metric-help').parentElement.hidden=chain;
  if(!chain)return;
  try{
    loading??=import('./pool-workspace.js').then(module=>module.initPoolWorkspace());
    research=await loading;
    if(location.hash===hash) research.show(hash.split('/')[1]);
  }catch(e){
    loading=null;
    el('chain-error').hidden=false;
    el('chain-error').textContent='回购数据未能载入，请重新打开本页。'+e.message;
  }
}
function activate(index){
  const hash=index?'#buybacks'+(research?.current()?'/'+research.current():''):'#fundamentals';
  if(hash!==location.hash)location.hash=hash;
  else route();
}
tabs.forEach((tab,index)=>{
  tab.onclick=()=>activate(index);
  tab.onkeydown=e=>{
    if(!['ArrowRight','ArrowLeft','Home','End'].includes(e.key))return;
    e.preventDefault();
    const next=e.key==='Home'?0:e.key==='End'?1:1-index;
    tabs[next].focus();
    activate(next);
  };
});
window.addEventListener('hashchange',route);
route();
