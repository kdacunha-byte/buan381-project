/* Numerical engine. Embedded verbatim in index.html; no network or libraries. */
(function(root){
'use strict';
const C={}; let teams=[];
C.init=data=>{teams=[...new Set(data.f1.map(r=>r.team_name))].sort();};
C.defaults={seed:10,share:.7,folds:5,knots:3,k:15};
C.lambdaGrid=[0,.0001,.001,.01,.1,1,10]; C.kGrid=[3,5,9,15,25,41];
C.config=t=>t==='f1'?{target:'lap_duration',numeric:['lap_number','tyre_age'],cats:['compound','team_name']}:{target:'phishing',numeric:['host_length','subdomains','host_digit_count','host_hyphen_count'],cats:[]};
const mean=a=>a.reduce((s,x)=>s+x,0)/a.length;
const sd=a=>{const m=mean(a);return Math.sqrt(mean(a.map(x=>(x-m)**2)));};
const dot=(a,b)=>a.reduce((s,x,i)=>s+x*b[i],0);
const quantile=(a,p)=>{const x=[...a].sort((a,b)=>a-b),u=(x.length-1)*p,i=Math.floor(u);return x[i]+(u-i)*(x[Math.min(i+1,x.length-1)]-x[i]);};
const clamp=(x,a,b)=>Math.max(a,Math.min(b,x));
C.mean=mean;C.sd=sd;C.quantile=quantile;C.dot=dot;
C.stats=a=>({mean:mean(a),median:quantile(a,.5),sd:sd(a)*Math.sqrt(a.length/(a.length-1)),min:Math.min(...a),max:Math.max(...a)});
C.corr=(a,b)=>{let am=mean(a),bm=mean(b);return mean(a.map((x,i)=>(x-am)*(b[i]-bm)))/(sd(a)*sd(b));};
C.rng=seed=>{let x=(Number(seed)>>>0)||1;return()=>{x^=x<<13;x^=x>>>17;x^=x<<5;return(x>>>0)/4294967296;};};
C.partition=(n,s)=>{const rand=C.rng(s.seed),order=Array.from({length:n},(_,i)=>i);for(let i=n-1;i>0;i--){const j=Math.floor(rand()*(i+1));[order[i],order[j]]=[order[j],order[i]];}const nt=Math.floor(n*s.share),k=Math.min(s.folds,nt),fold=Array(n).fill(-1);order.slice(0,nt).forEach((r,i)=>fold[r]=i%k);return{train:order.slice(0,nt).sort((a,b)=>a-b),test:order.slice(nt).sort((a,b)=>a-b),fold,k};};
C.specs=(t,s)=>t==='f1'?[1,2,3,4].map(d=>({id:'poly'+d,degree:d})).concat([{id:'spline',knots:s.knots},{id:'linear'},{id:'knn',k:s.k}]):[{id:'lpm'},{id:'logit'},{id:'probit'},{id:'knn',k:s.k}];
C.label=s=>s.id.startsWith('poly')?'Polynomial degree '+s.degree:({spline:'Natural cubic spline',linear:'Multivariate linear',knn:'k-nearest neighbors',lpm:'Linear probability',logit:'Logit',probit:'Probit'}[s.id]);
// Gaussian elimination with partial pivoting; used on small standardized systems.
function solve(A,b){let a=A.map((r,i)=>[...r,b[i]]),n=b.length;for(let j=0;j<n;j++){let p=j;for(let i=j+1;i<n;i++)if(Math.abs(a[i][j])>Math.abs(a[p][j]))p=i;[a[j],a[p]]=[a[p],a[j]];if(Math.abs(a[j][j])<1e-12)throw Error('Singular design: choose another partition or a simpler basis.');for(let i=j+1;i<n;i++){let m=a[i][j]/a[j][j];for(let k=j;k<=n;k++)a[i][k]-=m*a[j][k];}}let x=Array(n).fill(0);for(let i=n-1;i>=0;i--){let v=a[i][n];for(let j=i+1;j<n;j++)v-=a[i][j]*x[j];x[i]=v/a[i][i];}return x;}
function gram(X,y,w){const n=X.length,p=X[0].length,A=Array.from({length:p},()=>Array(p).fill(0)),b=Array(p).fill(0);for(let i=0;i<n;i++){let wi=w?w[i]:1;for(let j=0;j<p;j++){b[j]+=wi*X[i][j]*y[i]/n;for(let k=0;k<=j;k++)A[j][k]+=wi*X[i][j]*X[i][k]/n;}}for(let j=0;j<p;j++)for(let k=0;k<j;k++)A[k][j]=A[j][k];return{A,b};}
function quadratic(A,b,penalty,lambda,start){if(!lambda||penalty==='none')return solve(A,b);let p=b.length;if(penalty==='ridge')return solve(A.map((r,i)=>r.map((v,j)=>v+(i===j&&i>0?2*lambda:0))),b);let beta=start?[...start]:Array(p).fill(0);for(let it=0;it<20000;it++){let change=0;for(let j=0;j<p;j++){let v=b[j];for(let k=0;k<p;k++)if(k!==j)v-=A[j][k]*beta[k];let next=j===0?v/A[j][j]:Math.sign(v)*Math.max(0,Math.abs(v)-lambda)/A[j][j];change=Math.max(change,Math.abs(next-beta[j]));beta[j]=next;}if(change<1e-10)return beta;}throw Error('Coordinate descent did not converge.');}
// Accurate normal CDF: positive series near zero; Mills ratio continued fraction in tails.
C.normal=z=>{if(z===0)return .5;const x=Math.abs(z),phi=Math.exp(-x*x/2)/Math.sqrt(2*Math.PI);let tail;if(x<3){let term=x,sum=x;for(let k=1;k<200;k++){term*=x*x/(2*k+1);sum+=term;if(Math.abs(term)<Math.abs(sum)*1e-16)break;}tail=.5-phi*sum;}else{let v=0;for(let k=80;k>=1;k--)v=k/(x+v);tail=phi/(x+v);}return z<0?Math.max(0,tail):Math.min(1,1-tail);};
const sigmoid=x=>x>=0?1/(1+Math.exp(-x)):Math.exp(x)/(1+Math.exp(x));
function preprocess(rows,s,t){let cfg=C.config(t),prep={kind:s.id,degree:s.degree,levels:teams,center:0,scale:1,knots:[]};if(s.degree||s.id==='spline'){let a=rows.map(r=>r.lap_number);prep.center=mean(a);prep.scale=sd(a)||1;let z=a.map(v=>(v-prep.center)/prep.scale);if(s.id==='spline')prep.knots=[Math.min(...z),...Array.from({length:s.knots},(_,i)=>quantile(z,(i+1)/(s.knots+1))),Math.max(...z)];}
  prep.names=s.degree?Array.from({length:s.degree},(_,i)=>'z(lap)^'+(i+1)):s.id==='spline'?['z(lap)',...Array.from({length:s.knots},(_,i)=>'spline_'+(i+1))]:cfg.numeric.concat(t==='f1'?['compound=SOFT',...teams.slice(1).map(x=>'team='+x)]:[]);
  const raw=rows.map(r=>features(r,prep,t));prep.means=prep.names.map((_,j)=>mean(raw.map(x=>x[j])));prep.scales=prep.names.map((_,j)=>sd(raw.map(x=>x[j]))||1);return prep;
}
function features(r,p,t){if(p.degree){const z=(r.lap_number-p.center)/p.scale;return Array.from({length:p.degree},(_,i)=>z**(i+1));}if(p.kind==='spline'){let z=(r.lap_number-p.center)/p.scale,k=p.knots,last=k[k.length-1],ref=k[k.length-2],d=a=>(Math.max(0,z-a)**3-Math.max(0,z-last)**3)/(last-a);return[z,...k.slice(0,-2).map(a=>d(a)-d(ref))];}return C.config(t).numeric.map(k=>r[k]).concat(t==='f1'?[r.compound==='SOFT'?1:0,...p.levels.slice(1).map(x=>r.team_name===x?1:0)]:[]);}
function design(rows,p,t){return rows.map(r=>[1,...features(r,p,t).map((v,j)=>(v-p.means[j])/p.scales[j])]);}
C.design=design;
C.fit=(rows,s,t)=>{let prep=preprocess(rows,s,t),X=design(rows,prep,t),y=rows.map(r=>r[C.config(t).target]),model={spec:{...s},task:t,prep,iterations:1,converged:true};if(s.id==='knn'){model.X=X;model.y=y;model.ids=rows.map(r=>r.row_id);return model;}let lambda=s.lambda||0,penalty=s.penalty||'none';if(!['logit','probit'].includes(s.id)){let q=gram(X,y,Array(y.length).fill(2));model.beta=quadratic(q.A,q.b,penalty,lambda);return model;}
  const probit=s.id==='probit',link=probit?C.normal:sigmoid,p=X[0].length;
  const objective=b=>{let cost=0;for(let i=0;i<X.length;i++){let mu=clamp(link(dot(X[i],b)),1e-15,1-1e-15);cost-=y[i]*Math.log(mu)+(1-y[i])*Math.log(1-mu);}return cost/y.length+lambda*b.slice(1).reduce((v,x)=>v+(penalty==='lasso'?Math.abs(x):x*x),0);};
  let beta=Array(p).fill(0);beta[0]=probit?0:Math.log(mean(y)/(1-mean(y)));let cost=objective(beta);model.converged=false;
  for(let it=0;it<200;it++){let w=[],z=[];for(let i=0;i<X.length;i++){let eta=dot(X[i],beta),mu=clamp(link(eta),1e-12,1-1e-12),der=probit?Math.max(1e-12,Math.exp(-eta*eta/2)/Math.sqrt(2*Math.PI)):mu*(1-mu);w.push(Math.max(1e-10,der*der/(mu*(1-mu))));z.push(eta+(y[i]-mu)/der);}const q=gram(X,z,w),next=quadratic(q.A,q.b,penalty,lambda,beta);let alpha=1,b=next,nc=objective(b);for(let ls=0;nc>cost+1e-12&&ls<30;ls++){alpha/=2;b=beta.map((v,j)=>v+alpha*(next[j]-v));nc=objective(b);}let delta=Math.max(...beta.map((v,j)=>Math.abs(v-b[j])));beta=b;cost=nc;model.iterations=it+1;if(delta<1e-8){model.converged=true;break;}}
  if(!model.converged)throw Error(s.id+' failed to converge.');model.beta=beta;return model;
};
C.neighbors=(m,rows,maxK)=>{const X=design(rows,m.prep,m.task);return X.map(x=>{let best=[];for(let i=0;i<m.X.length;i++){let d=0;for(let j=1;j<x.length;j++)d+=(x[j]-m.X[i][j])**2;d=Math.floor(d*1e10+.5);let last=best[best.length-1];if(best.length<maxK||d<last.d||d===last.d&&m.ids[i]<last.id){let a={d,id:m.ids[i],y:m.y[i]},at=best.length;while(at>0&&(best[at-1].d>d||best[at-1].d===d&&best[at-1].id>a.id))at--;best.splice(at,0,a);if(best.length>maxK)best.pop();}}return best.map(v=>v.y);});};
C.predict=(m,rows)=>{if(m.spec.id==='knn')return C.neighbors(m,rows,m.spec.k).map(a=>mean(a));let X=design(rows,m.prep,m.task);return X.map(x=>{let v=dot(x,m.beta);return m.spec.id==='logit'?sigmoid(v):m.spec.id==='probit'?C.normal(v):v;});};
C.auc=(y,s)=>{let pairs=y.map((v,i)=>({y:v,s:s[i]})).sort((a,b)=>a.s-b.s),n1=y.reduce((a,b)=>a+b,0),rankSum=0;for(let i=0;i<pairs.length;){let j=i+1;while(j<pairs.length&&pairs[j].s===pairs[i].s)j++;let rank=(i+1+j)/2;for(let k=i;k<j;k++)if(pairs[k].y)rankSum+=rank;i=j;}return n1&&n1<y.length?(rankSum-n1*(n1+1)/2)/(n1*(y.length-n1)):NaN;};
C.metrics=(rows,p,t,threshold=.5)=>{let y=rows.map(r=>r[C.config(t).target]);if(t==='f1')return{rmse:Math.sqrt(mean(y.map((v,i)=>(v-p[i])**2)))};let tn=0,fp=0,fn=0,tp=0;for(let i=0;i<y.length;i++){if(y[i])p[i]>=threshold?tp++:fn++;else p[i]>=threshold?fp++:tn++;}return{accuracy:(tp+tn)/y.length,auc:C.auc(y,p),tn,fp,fn,tp,sensitivity:tp/(tp+fn),specificity:tn/(tn+fp),outside:p.filter(v=>v<0||v>1).length};};
C.roc=(y,s)=>{let a=y.map((v,i)=>({y:v,s:s[i]})).sort((a,b)=>b.s-a.s),P=y.reduce((a,b)=>a+b,0),N=y.length-P,tp=0,fp=0,out=[[0,0]];for(let i=0;i<a.length;){let j=i;while(j<a.length&&a[j].s===a[i].s){a[j].y?tp++:fp++;j++;}out.push([fp/N,tp/P]);i=j;}return out;};
const metricKeys=t=>t==='f1'?['rmse']:['accuracy','auc'];
C.evaluate=(rows,t,s,part)=>{const train=part.train.map(i=>rows[i]),test=part.test.map(i=>rows[i]),model=C.fit(train,s,t),trainPred=C.predict(model,train),testPred=C.predict(model,test),folds=[];for(let f=0;f<part.k;f++){let tr=part.train.filter(i=>part.fold[i]!==f).map(i=>rows[i]),va=part.train.filter(i=>part.fold[i]===f).map(i=>rows[i]);folds.push(C.metrics(va,C.predict(C.fit(tr,s,t),va),t));}return{spec:s,model,train:C.metrics(train,trainPred,t),cv:Object.fromEntries(metricKeys(t).map(k=>[k,mean(folds.map(v=>v[k]))])),test:C.metrics(test,testPred,t),trainPred,testPred,foldMetrics:folds};};
C.better=(a,b,t)=>t==='f1'?a.cv.rmse<b.cv.rmse-1e-10:a.cv.accuracy>b.cv.accuracy+1e-10;
C.benchmark=(rows,t,s)=>{let part=C.partition(rows.length,s),results=C.specs(t,s).map(sp=>C.evaluate(rows,t,sp,part)),best=results.reduce((a,b)=>C.better(b,a,t)?b:a),poly=t==='f1'?results.slice(0,4).reduce((a,b)=>C.better(b,a,t)?b:a):null;return{settings:{...s},part,results,best:best.spec.id,bestPoly:poly?.spec.id};};
C.tune=(rows,t,bench)=>{let out={};for(const base of bench.results){let id=base.spec.id,groups={};if(id==='knn'||id==='spline'){const key=id==='knn'?'k':'knots',grid=id==='knn'?C.kGrid:[1,2,3,4,5];groups.complexity=grid.map(value=>({...C.evaluate(rows,t,{...base.spec,[key]:value},bench.part),value}));}else for(const penalty of ['ridge','lasso'])groups[penalty]=C.lambdaGrid.map(value=>({...C.evaluate(rows,t,{...base.spec,penalty,lambda:value},bench.part),value}));out[id]={};for(const [name,path] of Object.entries(groups)){let best=path.reduce((a,b)=>C.better(b,a,t)?b:a);out[id][name]={path,best};}}return out;};
// The charts and CSV export use the same categories, cut points and counts.
// Identifiers and the binary response never enter a numeric histogram.
C.frequencies=(rows,key)=>{
  const levels=new Map();
  for(const row of rows){
    const label=String(row[key]);
    levels.set(label,(levels.get(label)||0)+1);
  }
  return [...levels.keys()].sort().map(label=>({label,count:levels.get(label),share:levels.get(label)/rows.length}));
};
C.histogram=(rows,key)=>{
  const values=rows.map(r=>r[key]),lo=Math.min(...values),hi=Math.max(...values);
  const n=Math.min(14,Math.max(3,new Set(values).size)),width=(hi-lo||1)/n;
  const bins=Array.from({length:n},(_,i)=>({
    lower:lo+i*width,upper:i===n-1?hi:lo+(i+1)*width,
    count:0,legitimate:0,phishing:0
  }));
  for(const r of rows){
    const i=Math.min(n-1,Math.floor((r[key]-lo)/width));
    bins[i].count++;
    if(r.phishing===0)bins[i].legitimate++;
    if(r.phishing===1)bins[i].phishing++;
  }
  return bins;
};
function distributionReport(rows,t,put){
  const {numeric,cats,target}=C.config(t);
  for(const key of t==='f1'?cats:[target]){
    for(const {label,count,share} of C.frequencies(rows,key)){
      const prefix=t+'.frequency.'+key+'.'+label.replaceAll(' ','_');
      put(prefix+'.count',count);
      put(prefix+'.share',share);
    }
  }
  for(const key of t==='f1'?[...numeric,target]:numeric){
    const fields=t==='f1'?['lower','upper','count']:['lower','upper','count','legitimate','phishing'];
    C.histogram(rows,key).forEach((bin,i)=>{
      for(const field of fields)put(t+'.histogram.'+key+'.'+i+'.'+field,bin[field]);
    });
  }
}
C.report=(data,benchmarks,tunings)=>{let report={};const put=(key,value)=>{if(Number.isFinite(value))report[key]=value;};for(const t of ['f1','cyber']){const rows=data[t],cfg=C.config(t),numeric=[...cfg.numeric,cfg.target];distributionReport(rows,t,put);for(const col of numeric)for(const [key,v] of Object.entries(C.stats(rows.map(r=>r[col]))))put(`${t}.describe.${col}.${key}`,v);for(const a of numeric)for(const b of numeric)put(`${t}.correlation.${a}.${b}`,C.corr(rows.map(r=>r[a]),rows.map(r=>r[b])));let b=benchmarks[t];put(`${t}.rows.train`,b.part.train.length);put(`${t}.rows.test`,b.part.test.length);const add=(prefix,r)=>{for(const split of ['train','cv','test'])for(const [key,v] of Object.entries(r[split]))put(`${prefix}.${split}.${key}`,v);if(r.model.beta)r.model.beta.forEach((v,i)=>put(`${prefix}.beta.${i}`,v));r.model.prep.knots.forEach((v,i)=>put(`${prefix}.knot.${i}`,v*r.model.prep.scale+r.model.prep.center));};for(const r of b.results)add(`${t}.benchmark.${r.spec.id}`,r);if(tunings?.[t])for(const [id,variants] of Object.entries(tunings[t]))for(const [name,obj] of Object.entries(variants)){obj.path.forEach((r,i)=>add(`${t}.tuning.${id}.${name}.${i}`,r));put(`${t}.tuned.${id}.${name}.value`,obj.best.value);add(`${t}.tuned.${id}.${name}`,obj.best);}}return report;};
if(typeof module!=='undefined')module.exports=C;else root.Core=C;
})(typeof window!=='undefined'?window:globalThis);
