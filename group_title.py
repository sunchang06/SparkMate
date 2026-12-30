"""Only a selected, exact sidebar row can establish a member-count suffix.

Do not use this display-only match to authorize unattended sends.
"""
MATCH = r"""(title, name, confirm=false)=>{
 if(!title||typeof name!=='string'||!name)return false;
 const value=title.textContent.replace(/[\u200b\ufeff]/g,'').trim();
 const id=Symbol.for('sparkmate.selectedGroup');
 const proof=window[id];
 if(value===name)return true;
 if(!title.matches('.StackLayoutStackChatHeadertitle')||!value.startsWith(name)||
    !/^\s*(?:\([1-9]\d{0,5}\)|（[1-9]\d{0,5}）)$/.test(value.slice(name.length)))return false;
 if(!proof||proof.name!==name)return false;
 if(proof.title)return proof.title===title && proof.value===value;
 if(!confirm||performance.now()-proof.at>10000)return false;
 // A different literal name ending in digits must not impersonate the group.
 if([...document.querySelectorAll('.conversationConversationItemtitle')].some(
     e=>e.textContent.replace(/[\u200b\ufeff]/g,'').trim()===value))return false;
 proof.title=title;proof.value=value;
 return true;
}"""
