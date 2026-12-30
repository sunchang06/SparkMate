'use strict';
const repo='https://github.com/sunchang06/SparkMate';
const preview=document.querySelector('#preview');
for(const button of document.querySelectorAll('[data-image]')){
  button.addEventListener('click',()=>{
    for(const other of document.querySelectorAll('[data-image]'))other.setAttribute('aria-pressed',String(button===other));
    preview.src=button.dataset.image+'.png';
    preview.alt=button.textContent+'，图中为示例数据';
  });
}
async function loadFeed(){
  const response=await fetch('./feed.json',{cache:'no-cache'});
  if(!response.ok)return;
  const data=await response.json();
  if(!/^\d+\.\d+\.\d+$/.test(data.version))return;
  document.querySelector('#version').textContent='v'+data.version;
  document.querySelector('#download').href=repo+'/releases/download/v'+data.version+'/SparkMate-Setup-'+data.version+'-x64.exe';
  document.querySelector('#release').href=repo+'/releases/tag/v'+data.version;
  if(!Array.isArray(data.notices))return;
  const rows=data.notices.sort((a,b)=>b.date.localeCompare(a.date)).map(row=>{
    const article=document.createElement('article');
    for(const [tag,text] of [['time',row.date],['h3',row.title],['p',row.body]]){
      const node=document.createElement(tag);
      node.textContent=text;
      article.appendChild(node);
    }
    return article;
  });
  document.querySelector('#notices').replaceChildren(...(rows.length?rows:['暂无公告']));
}
loadFeed().catch(()=>{});
