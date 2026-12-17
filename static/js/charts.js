document.addEventListener('DOMContentLoaded',()=>{
  const data=window.sigpttChartData;
  if(!data||!window.Chart)return;
  const palette=['#3978b8','#13a889','#e9a23b','#d96270','#8064a2','#5b9fbc','#87b95b'];
  const common={responsive:true,maintainAspectRatio:false,plugins:{legend:{position:'bottom'}},scales:{y:{beginAtZero:true,ticks:{precision:0},grid:{color:'#edf1f5'}},x:{grid:{display:false}}}};
  const create=(id,type,labels,datasets,options={})=>{
    const canvas=document.getElementById(id);
    if(!canvas)return;
    new Chart(canvas,{type,data:{labels,datasets},options:{...common,...options}});
  };
  create('statesChart','doughnut',data.states.labels,[{label:'Expedientes',data:data.states.values,backgroundColor:palette,borderWidth:0}],{scales:{}});
  create('stagesChart','bar',data.stages.labels,[{label:'Expedientes',data:data.stages.values,backgroundColor:'#3978b8',borderRadius:7,maxBarThickness:42}],{plugins:{legend:{display:false}}});
  create('monthlyChart','line',data.monthly.labels,[{label:'Registrados',data:data.monthly.values,borderColor:'#3978b8',backgroundColor:'rgba(57,120,184,.15)',fill:true,tension:.25}],{plugins:{legend:{display:false}}});
  create('durationChart','bar',data.duration.labels,[{label:'Días promedio',data:data.duration.values,backgroundColor:'#e9a23b',borderRadius:7,maxBarThickness:42}],{plugins:{legend:{display:false}},scales:{y:{beginAtZero:true,title:{display:true,text:'Días'}},x:{grid:{display:false}}}});
  create('advisersChart','bar',data.advisers.labels,[{label:'Expedientes',data:data.advisers.values,backgroundColor:'#13a889',borderRadius:7,maxBarThickness:36}],{indexAxis:'y',plugins:{legend:{display:false}},scales:{x:{beginAtZero:true,ticks:{precision:0},grid:{color:'#edf1f5'}},y:{grid:{display:false}}}});
  create('evolutionChart','line',data.evolution.labels,[
    {label:'Aprobados',data:data.evolution.approved,borderColor:'#13a889',backgroundColor:'#13a889',tension:.25},
    {label:'Observaciones',data:data.evolution.observed,borderColor:'#d96270',backgroundColor:'#d96270',tension:.25},
  ]);
});
