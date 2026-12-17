document.addEventListener('DOMContentLoaded',()=>{
  const menu=document.getElementById('menuToggle');
  if(menu) menu.addEventListener('click',()=>document.getElementById('sidebar').classList.toggle('open'));
  document.querySelectorAll('.password-toggle').forEach(btn=>btn.addEventListener('click',()=>{
    const input=btn.parentElement.querySelector('input');
    input.type=input.type==='password'?'text':'password';
    btn.innerHTML=input.type==='password'?'<i class="bi bi-eye"></i>':'<i class="bi bi-eye-slash"></i>';
  }));
  const token=document.querySelector('meta[name="csrf-token"]')?.content;
  document.querySelectorAll('.mark-read').forEach(btn=>btn.addEventListener('click',async()=>{
    const response=await fetch(`/notificaciones/${btn.dataset.id}/leida`,{method:'POST',headers:{'X-CSRFToken':token}});
    if(response.ok){btn.closest('.notification-row').remove();}
  }));
});
