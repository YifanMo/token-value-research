import {DAY,clock,short} from './amm-data.js';

const margin={left:66,right:18,top:34,bottom:34};
const tickText=(value,d)=>(Math.abs(value)>=1e4||Math.abs(value)>0&&Math.abs(value)<1e-5?value.toExponential(1):value.toFixed(d))+'%';
const dim='#94a9bf',gold='#edc66d',mint='#8bdec2',blue='#93beff';
export function scatter(host,{points,start,end,markers,linked,onSelect,onShift,onMarker,pointText}) {
  const canvas=host.querySelector('canvas'),ctx=canvas.getContext('2d');
  const tip=host.querySelector('.amm-tip'),color=linked?blue:mint;
  let grid=[],flags=[],selected=null,over=null,drag=null,width,height,innerWidth,drawFrame;
  const span=end+DAY-start;
  const timeX=t=>margin.left+(t-start)*innerWidth/span;
  function draw(offset=0){
    ctx.clearRect(0,0,width,height);
    ctx.font='11px system-ui';ctx.lineWidth=1;
    const {left,top,bottom}=margin,H=height-top-bottom;
    let lo=0,hi=0;
    for(const point of points){lo=Math.min(lo,point.y);hi=Math.max(hi,point.y);}
    const compressed=hi>1e6 && lo>=0;
    // Extreme dust-pool prices otherwise collapse all sub-percent observations onto one pixel.
    const positiveLog=compressed && points.every(p=>p.y>0);
    const scaleY=v=>positiveLog?Math.log10(v):compressed?Math.log10(1+v):v;
    const unscale=v=>positiveLog?10**v:compressed?10**v-1:v;
    if(compressed){
      if(positiveLog){
        lo=points.reduce((bound,p)=>Math.min(bound,scaleY(p.y)),Infinity);
        if(lo===scaleY(hi))lo-=1;
      }
      hi=scaleY(hi);
      ctx.fillStyle=dim;ctx.textAlign='right';
      ctx.fillText(positiveLog?'对数轴 %':'log₁₀(1+%)',left-12,18);
    }
    const step=(hi-lo||.001)/4,unit=10**Math.floor(Math.log10(step));
    const spacing=Math.ceil(step/unit*2)/2*unit;
    const floor=Math.floor(lo/spacing)*spacing,ceil=Math.ceil(hi/spacing)*spacing||spacing;
    const y=v=>top+H*(ceil-v)/(ceil-floor);
    ctx.textAlign='right';ctx.fillStyle=dim;
    for(let v=floor;v<=ceil+spacing*.001;v+=spacing){
      const yy=y(v);
      ctx.fillText(tickText(unscale(v),Math.max(2,Math.min(7,1-Math.floor(Math.log10(spacing))))),left-9,yy+3);
      ctx.strokeStyle='#293a4d';ctx.beginPath();ctx.moveTo(left,yy);ctx.lineTo(left+innerWidth,yy);ctx.stroke();
    }
    const n=Math.max(2,Math.floor(innerWidth/114));
    for(let i=0;i<=n;i++){
      const t=start+Math.min(span-1,i*span/n);
      const label=span<=DAY?clock(t).slice(11,16):clock(t).slice(span>=185*DAY?0:5,10);
      ctx.textAlign=i===0?'left':i===n?'right':'center';
      ctx.fillText(label,timeX(t),height-10);
    }
    ctx.save();ctx.beginPath();ctx.rect(left-10,0,innerWidth+20,height-bottom+6);ctx.clip();ctx.translate(offset,0);
    // Keep the vertical line at the exact event time. Only move crowded badges.
    const gap=Math.min(21,innerWidth/Math.max(1,markers.length-1)),radius=Math.min(9,gap*.46);
    let prev=left-gap;
    flags=markers.map((item,i)=>({item,i,at:timeX(item.ts)})).sort((a,b)=>a.at-b.at).map(({item,i,at},j)=>{
      const x=Math.min(left+innerWidth-gap*(markers.length-j-1),Math.max(prev+gap,at));
      prev=x;
      ctx.setLineDash([3,4]);ctx.strokeStyle='#edc66d91';ctx.beginPath();ctx.moveTo(x,15+radius);ctx.lineTo(at,top);ctx.lineTo(at,height-bottom);ctx.stroke();ctx.setLineDash([]);
      ctx.fillStyle=gold;ctx.beginPath();ctx.arc(x,15,radius,0,2*Math.PI);ctx.fill();ctx.textAlign='center';ctx.fillStyle='#101b29';ctx.fillText(String(i+1),x,19,radius*1.65);
      return {x,item};
    });
    ctx.fillStyle=color;ctx.globalAlpha=points.length>5000?.47:.84;
    grid=points.map((point,i)=>{
      const xx=timeX(point.t),yy=y(scaleY(point.y));
      ctx.beginPath();ctx.arc(xx,yy,points.length>2000?1.75:points.length>300?2.3:3.6,0,2*Math.PI);ctx.fill();
      return {x:xx,y:yy,i};
    });
    ctx.globalAlpha=1;
    const active=grid[over??selected];
    if(active){
      ctx.strokeStyle=gold;ctx.lineWidth=1.5;ctx.beginPath();ctx.arc(active.x,active.y,6,0,Math.PI*2);ctx.stroke();
    }
    ctx.restore();
  }
  function resize(){
    const scale=Math.min(2,window.devicePixelRatio||1);
    width=canvas.clientWidth;height=canvas.clientHeight;
    if(width<110||!height)return;
    canvas.width=width*scale;canvas.height=height*scale;ctx.setTransform(scale,0,0,scale,0,0);
    innerWidth=width-margin.left-margin.right;draw();
  }
  function hit(e) {
    const rect=canvas.getBoundingClientRect(),x=e.clientX-rect.left,y=e.clientY-rect.top;
    if(y<=29){
      const flag=flags.filter(f=>Math.abs(f.x-x)<13).sort((a,b)=>Math.abs(a.x-x)-Math.abs(b.x-x))[0];
      if(flag)return flag;
    }
    let best=null,d=14**2;
    for(const a of grid){
      const dist=(a.x-x)**2+(a.y-y)**2;
      if(dist<d){best=a;d=dist;}
    }
    return best;
  }
  function highlight(item) {
    tip.hidden=!item;
    over=item?.i??null;
    if(item){
      const p=points[item.i];
      tip.textContent=item.item?item.item.label:pointText?pointText(p):clock(p.t)+' UTC · '+tickText(p.y,6)+' · '+short(p.row.id);
      tip.style.left=Math.max(4,Math.min(item.x+10,width-tip.offsetWidth-5))+'px';
      tip.style.top=Math.max(3,(item.y??60)-tip.offsetHeight-8)+'px';
    }
    draw();
  }
  canvas.onpointerdown=e=>{
    if(!e.isPrimary||e.button!==0)return;
    canvas.setPointerCapture(e.pointerId);drag={x:e.clientX,id:e.pointerId};tip.hidden=true;
  };
  canvas.onpointermove=e=>{
    if(drag&&e.pointerId!==drag.id)return;
    cancelAnimationFrame(drawFrame);
    drawFrame=requestAnimationFrame(()=>{
      if(drag)draw(e.clientX-drag.x);
      else if(e.pointerType!=='touch')highlight(hit(e));
    });
  };
  function cancel(){drag=null;cancelAnimationFrame(drawFrame);highlight(null);}
  canvas.onpointerleave=()=>{if(!drag)cancel();};
  canvas.onpointercancel=cancel;
  canvas.onpointerup=e=>{
    if(!drag||drag.id!==e.pointerId)return;
    const dx=e.clientX-drag.x;
    cancel();
    if(Math.abs(dx)>8){
      const diff=Math.sign(-dx)*Math.max(DAY,Math.abs(dx)*span/innerWidth);
      onShift(diff);return;
    }
    const a=hit(e);
    if(a?.item)onMarker(a.item);
    else if(a){
      selected=a.i;highlight(a);onSelect(points[selected],true);
    }
  };
  canvas.onkeydown=e=>{
    if(['ArrowLeft','ArrowRight','Home','End','Enter'].includes(e.key)){
      e.preventDefault();
      const i=selected??0;
      selected=e.key==='Home'?points.length-1:e.key==='End'?0:Math.max(0,Math.min(points.length-1,i+(e.key==='ArrowLeft'?1:e.key==='ArrowRight'?-1:0)));
      highlight(grid[selected]);onSelect(points[selected],e.key==='Enter');
    }
  };
  const observer=new ResizeObserver(resize);observer.observe(canvas);resize();
  return ()=>{observer.disconnect();cancelAnimationFrame(drawFrame);};
}
