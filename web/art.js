'use strict';
const paths={
 home:'M3 4h7v7H3zM14 4h7v7h-7zM3 15h7v6H3zM14 15h7v6h-7z',
 fly:'M8 10a4 4 0 1 1 8 0M8 10h8v6a4 4 0 0 1-8 0zM9 7 6 4m9 3 3-3M8 11 4 9V7m12 4 4-2V7M8 14H3m13 0h5M8 17l-4 2v2m12-4 4 2v2M12 11v8',
 stock:'M4 20V4m0 16h17M8 15l4-5 3 2 6-8M16 4h5v5',
 report:'M14 3H5v18h14V8zM14 3v5h5M9 12h6m-6 4h6',
 trade:'M3 7h17l-4-4m5 14H4l4 4',
 clock:'M3 12a9 9 0 1 0 2-6L3 8m0-5v5h5m4 0v5l3 2',
 gear:'M10 3l-1 2-2 1-2-.5L3 9l1.5 1.5v3L3 15l2 3.5 2-.5 2 1 1 2h4l1-2 2-1 2 .5 2-3.5-1.5-1.5v-3L21 9l-2-3.5-2 .5-2-1-1-2zM15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0',
 cal:'M4 6h16v15H4zM4 10h16M8 3v5m8-5v5',
 chevron:'m7 10 5 5 5-5',right:'m9 6 6 6-6 6',arrow:'M4 12h16m-6-6 6 6-6 6',
 up:'M5 19 19 5M6 5h13v13',close:'M6 6l12 12M6 18 18 6',plus:'M5 12h14M12 5v14',
 crown:'M3 6l5 5 4-7 4 7 5-5-2 11H5zM6 20h12',
 heart:'M12 21 4 13C-3 6 7 0 12 8c5-8 15-2 8 5z',
 leaf:'M20 4Q4 3 4 14q1 7 8 5 9-1 8-15M3 21 15 9',
 play:'M7 4v16l13-8z',pause:'M8 5v14m8-14v14',
 check:'m4 12 5 5L20 6',flask:'M9 3h6m-5 0v7L4 19q0 2 2 2h12q2 0 2-2l-6-9V3M7 15h10',
 refresh:'M20 8A9 9 0 1 0 20 16M20 3v6h-6',book:'M12 6Q9 3 3 4v15q6-1 9 2 3-3 9-2V4q-6-1-9 2v15',
 wallet:'M4 7V5L17 3v4M3 7h18v13H3zM21 11h-6v5h6',
 spark:'M12 2l2.5 7.5L22 12l-7.5 2.5L12 22l-2.5-7.5L2 12l7.5-2.5z',
 copy:'M9 9h11v12H9zM5 16H4V3h11v2',menu:'M3 5h18M3 12h18M3 19h18',
 info:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 11v5m0-9v.5',
 search:'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0M15 15l6 6',
 reset:'M4 4v6h6M4 10a8 8 0 1 1 1 7',
 link:'M10 13a5 5 0 0 0 7 0l3-3a5 5 0 0 0-7-7l-2 2M14 11a5 5 0 0 0-7 0l-3 3a5 5 0 0 0 7 7l2-2',
 download:'M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5'
};
function icon(key,size=18) {
 return `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="${key==='play'?'currentColor':'none'}" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${paths[key]}"/></svg>`
}
const colors=[['#fb6640','#b83e29','#ffe077'],['#a38aff','#6456b8','#ddb9ff'],['#3499f3','#2f54a0','#8cdbff'],['#f8a62b','#b76118','#ffdf68'],['#41bea0','#247b69','#b0ee94'],['#ef7898','#ad3a65','#ffcba3']];
function fly(id,hero=false){
 const [hot,dark,light]=colors[(id-1)%6];
 // A deliberately blocky, hand-drawn fruit fly. Shared silhouette, individual eye and abdomen palettes.
 const c={'#':'#0f2528','+':'#273b40','-':'#466568','w':'#fcffff','h':'#D0F8F4','s':'#8ccbc8','b':'#5b9097','o':hot,'r':dark,'y':light};
 const rows=[
 '         ####               #####        ',
 '       ##wwhh##           ##hhwww##      ',
 '      #wwhhhhsh#         #hhhhhhhs#      ',
 '     #whhhhshhhs#       #hhshhhhhs#      ',
 '     #whhhshshhhs#     #hhshhshhsb#      ',
 '     #hhhshhhshhs#    #hhshhhshssb#      ',
 '      #shhhhshhshs#  #hshhhshhssb#       ',
 '       #sshhhshhsb# #hshhshhssbb#        ',
 '        ##ssshshsb##hshshssbb##          ',
 '          ##bsshsb#hsssbb###      ##     ',
 '            ##bbsbsbb###        ##       ',
 '          ######++###-##########     ##  ',
 '       ###--+##+--++##-yoooorr##   ##    ',
 '     ##yyyo##+---++#yoowwoooorr###       ',
 '    #+oyyo#+---+++#yoowwwoooorr#oo#      ',
 '   #++ooo#+---+++#yoooowoooorrr#orr#     ',
 '  #yo#rr#++-+++++#yooooooooorrr#orr#     ',
 ' #yyo#+#+++++++++#ooooooooorrrr#rrr#     ',
 ' #yo#+#++++++++++#oooooooorrrr##rr#      ',
 ' #o#++#+++++++####orrooorrrrr#++##       ',
 ' ##++#rr+++###--+##rrrrrrrr##++#         ',
 '  ###orr###++++#####+#######++#          ',
 '     ### ##+++##   ##++++++###           ',
 '        ### ##  ##   ######  ##          ',
 '     ###  ##      #    ##      ##        ',
 '    #    #        #   #          ##      ',
 '  ##     #         #  #           ###    ',
 '       ##         ##   ##                ',
 ];
 const shapes={};
 rows.forEach((line,y)=>{
    for(let x=0;x<line.length;){
       let ch=line[x],end=x+1;while(line[end]===ch)end++;
       if(c[ch])shapes[ch]=(shapes[ch]||'')+`M${x} ${y}h${end-x}v1H${x}Z`;
       x=end;
    }
 });
 return `<svg aria-hidden="true" class="${hero?'specimen':'bug'}" viewBox="0 0 41 29" shape-rendering="crispEdges">${Object.entries(shapes).map(([ch,d])=>`<path fill="${c[ch]}" d="${d}"/>`).join('')}</svg>`;
}

