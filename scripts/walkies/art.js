/* Original vector art and frame-addressable animation for Walkies. */
window.setupWalkies = scene => {
  const canvas = document.querySelector('canvas')
  const c = canvas.getContext('2d')
  const tau = 2 * Math.PI
  const clamp = n => Math.min(1, Math.max(0, n))
  const ease = n => { const x = clamp(n); return x * x * (3 - 2 * x) }
  const pulse = (t, start, end, ramp = .3) => ease((t - start) / ramp) * ease((end - t) / ramp)
  const rand = n => (Math.sin(n * 127.17 + 13.23) * 43758.5453) % 1 + 1
  const noise = n => rand(n) % 1
  const rect = (x, y, w, h, color) => { c.fillStyle = color; c.fillRect(x, y, w, h) }
  const ellipse = (x, y, rx, ry, color, a = 0) => {
    c.beginPath(); c.ellipse(x, y, rx, ry, a, 0, tau); c.fillStyle = color; c.fill()
  }
  const box = (x, y, w, h, r, color) => {
    c.beginPath(); c.roundRect(x, y, w, h, r); c.fillStyle = color; c.fill()
  }
  const fill = (p, color) => { c.fillStyle = color; c.fill(new Path2D(p)) }
  const stroke = (p, color, width) => {
    c.lineCap = 'round'; c.lineJoin = 'round'; c.strokeStyle = color; c.lineWidth = width; c.stroke(new Path2D(p))
  }
  const grad = (x, y, a, b, from, to) => {
    const g = c.createLinearGradient(x, y, a, b); g.addColorStop(0, from); g.addColorStop(1, to); return g
  }
  const glow = (x, y, r, color) => {
    const g = c.createRadialGradient(x, y, 0, x, y, r); g.addColorStop(0, color); g.addColorStop(1, '#0000')
    ellipse(x, y, r, r, g)
  }
  const letters = (label, x, y, size, color) => {
    c.fillStyle = color; c.font = `600 ${size}px Georgia, serif`; c.fillText(label, x, y)
  }
  const textured = (count, x, y, w, h, colors) => {
    for (let i = 0; i < count; i++) rect(x + noise(i * 5 + 1) * w, y + noise(i * 5 + 2) * h,
      1 + 2 * noise(i * 5 + 3), 1, colors[i % colors.length])
  }
  function street(t) {
    rect(186, 32, 908, 494, grad(220, 30, 1000, 530, '#243250', '#497486'))
    glow(829, 186, 281, '#a1cbd43c')
    ellipse(839, 143, 55, 55, '#a8c4c9')
    const buildings = [[195,252,112,218],[302,208,101,248],[396,265,135,200],[524,231,83,232],
      [606,295,92,168],[685,259,115,208],[791,306,142,168],[916,225,99,253],[1007,274,88,208]]
    buildings.forEach(([x,y,w,h],i) => {
      rect(x,y,w,h,i%2 ? '#243748' : '#31465b')
      rect(x,y,w,5,'#64818a55'); rect(x+w-5,y,5,h,'#152a40')
      for(let col=0;col<Math.floor(w/25);col++) for(let row=0;row<Math.floor((h-38)/25);row++) {
        if(noise(i*31+col*17+row*109) < .45) continue
        const wx=x+12+col*25, wy=y+16+row*25
        rect(wx,wy,9,12,noise(i+row+col*23)>.5?'#d9a46c99':'#648b9fa0')
      }
    })
    rect(185,432,911,95,'#182b3b')
    for(let i=0;i<23;i++) {
      const x=190+noise(i+40)*908, y=450+noise(i+70)*56
      ellipse(x,y,16+noise(i)*42,1+noise(i+4)*2,['#d3a17866','#5f99ad75','#b4646253'][i%3])
    }
    if(t<5.2){
      const x=460 + ease(t/3.8)*550
      fill(`M${x} 467q10 -17 30 -18l31 0 17 18 13 4v10h-100v-10z`,'#493747')
      ellipse(x+19,481,7,7,'#182332'); ellipse(x+75,481,7,7,'#182332')
      glow(x+92,473,34,'#ffe2a17e'); rect(x+89,470,7,4,'#f9dc9e')
    }
    for(let i=0;i<135;i++) {
      const x=188 + noise(i*17)*902
      const y=35 + (noise(i*11)*491+t*(61+noise(i*19)*103))%491
      stroke(`M${x} ${y}l-3 ${5+noise(i*23)*18}`,'#b8dbe335',1+noise(i*29))
    }
  }
  function room(t) {
    rect(0,0,1280,720,grad(0,0,1280,720,'#2d2534','#141c2a'))
    glow(176,423,564,'#ad644252')
    c.save(); c.beginPath(); c.roundRect(186,32,908,494,17); c.clip()
    street(t)
    fill('M218 34h101L195 379V250z','#cde9f012')
    fill('M883 34h37L725 526h-41z','#e2f2f517')
    c.restore()
    stroke('M187 512V52q0 -20 21 -20h865q21 0 21 20v466',' #1b1c2c'.trim(),24)
    stroke('M188 516V51q0 -17 21 -17h862q21 0 21 17v461','#835b52',8)
    stroke('M639 41v473M188 372h906','#372d3b',12)
    stroke('M633 41v474M188 368h906','#946456',4)
    rect(0,533,1280,187,grad(0,533,0,720,'#754c48','#232135'))
    fill('M0 533L120 514H1165l115 19v20H0z','#a47058')
    stroke('M0 554h1280M17 666q230 -28 539 -4t707 -9','#443340',3)
    stroke('M98 581q252 26 519 5t564 -4M95 697q230 -12 423 -9t698 -7','#ab71633e',2)
    for (let i=0;i<14;i++) stroke(`M${i*99} 558q70 4 126 3`,'#5438417a',1)
    // Warm table lamp, trailing plant and a mug with steam.
    glow(121,346,288,'#ffad594a')
    rect(108,415,9,116,'#8f6b59'); ellipse(112,530,48,11,'#432c34')
    fill('M64 342q48-18 96 0l41 81q-90 24-178 0z',grad(20,345,196,420,'#a75f48','#f3bd74'))
    stroke('M27 418q88 24 171 0','#ffe2aa',4)
    box(1113,490,66,58,8,'#754a55'); ellipse(1146,491,34,10,'#ba8271')
    stroke('M1144 491q-18-95 24-144M1144 488q-47-67-21-100M1143 485q51-78 60-49','#697568',5)
    ellipse(1164,373,12,30,'#5d8375',.55); ellipse(1119,407,14,24,'#708a75',-.37)
    ellipse(1192,437,22,12,'#6a8e79',-.57); ellipse(1156,442,24,11,'#6c9b88',-.74)
    box(994,613,44,33,6,'#447a85'); ellipse(1016,614,21,6,'#a8c6ba')
    stroke('M1039 620q28 0 16 17q-4 7-17 4','#528692',5)
    for(let i=0;i<2;i++){
      let d=(t*28+i*17)%34
      stroke(`M${1011+i*8} ${608-d}q-5 -8 5 -13`,'#efddbc38',1.5)
    }
  }
  function eye(x,y,blink,side,color='#3c272f',height=23) {
    const open = Math.max(1.7, height * (1-blink))
    ellipse(x,y,12,open,'#fff0d6')
    if(open>3){ ellipse(x+side,y+1,6.6,open*.76,color); ellipse(x+side-2,y-4,2.3,2.3,'#fff') }
  }
  function blink(t,beats) {
    return Math.max(0,...beats.map(([when,length])=>Math.max(0,1-Math.abs(t-when)/length)))
  }
  function mouth(t,who) {
    const cue=scene.dialogue.find(item=>item.character===who && t>=item.start && t<item.end)
    if (!cue) return 0
    const step=(t-cue.start)*scene.fps,index=Math.floor(step)
    const prev=cue.mouth?.[index]||0,next=cue.mouth?.[index+1]||0
    return prev+(next-prev)*(step-index)
  }
  function dog(t) {
    const talk=mouth(t,'pip')
    const confusion=pulse(t,4.35,7.0,.42)+.65*pulse(t,14.0,19.5,.65)
    const lookDown=pulse(t,14.08,15.53,.35)
    c.save(); c.translate(440,526+Math.sin(t*2.6)*1.3)
    ellipse(0,107,161,29,'#231d2a73')
    const tail = pulse(t,0,4.5)*Math.sin(t*14)*13
    stroke(`M-91 65q-105 15-109 ${-67+tail}`,'#54303a',31)
    stroke(`M-93 60q-91 14-102 ${-65+tail}`,'#b45f45',24)
    ellipse(-10,23,110,91,grad(-70,-30,75,110,'#ed9e6c','#a25b54'))
    ellipse(16,36,67,77,'#eec39d')
    ellipse(-61,105,43,19,'#de956e'); ellipse(66,104,37,19,'#dfab85')
    stroke('M-61 104l-3 6m17-6l-2 7M65 105l-2 6m14-8l-2 7','#a1675f',2)
    fill('M-68 -45q72-19 144 14l-2 14q-68-18-141-9z','#447c86')
    ellipse(41,-16,12,15,'#eed49d'); ellipse(42,-15,7,9,'#bd8a59')
    c.save(); c.translate(9,-90+lookDown*9); c.rotate(-.035+confusion*.108)
    const earLift=Math.sin(t*4)*2 + pulse(t,.5,1.65)*12
    fill(`M-53 -32q-58 ${-88-earLift} -78 -52q-22 25 12 107q18 22 39-16z`,'#623e45')
    fill('M-54 -36q-59-67-75-34q-11 27 18 83q15 15 28-12z','#b16a54')
    fill('M54 -41q46-82 67-62q25 21 13 89q-16 38-53 27z','#623e45')
    fill('M64-43q35-68 53-51q10 27 3 63q-11 19-41 31z','#ce8670')
    ellipse(0,0,106,82,grad(-60,-77,66,65,'#f6c894','#d68466'))
    fill('M-35 -71q-65 8-70 58q4 37 43 41q26-35 27-99z','#ab604d')
    fill('M-28-72q17-8 41-7q-6 20 2 34l-17 34q-17-18-26-61z','#f3dfbb')
    const closed=blink(t,[[.69,.12],[3.56,.13],[7.54,.11],[13.98,.14],[19.20,.12]])
    const down=lookDown*9
    eye(-36,-11+down,closed,3); eye(34,-15+down,closed,3)
    stroke(`M-51 ${-40-confusion*8}q17 -13 33 1M20 ${-43+confusion*5}q14 -11 31 0`,'#774349',4)
    ellipse(-14,36,48,37,'#f6d8ab'); ellipse(28,38,46,35,'#f6d8ab')
    ellipse(7,54,20+talk*5,4+talk*18,'#523344')
    if(talk>.35) ellipse(8,58+talk*7,11,3+talk*3,'#d5848b')
    ellipse(7,24,28,17,'#422c39')
    ellipse(1,18,10,4,'#a17476',-.15)
    for(const x of [-37,-30,38,46]) ellipse(x,36+(x%3),1.8,1.8,'#a37567')
    c.restore(); c.restore()
  }
  function cat(t) {
    const talk=mouth(t,'miso')
    const calm=blink(t,[[2.2,.14],[6.55,.15],[14.73,.2],[19.04,.43]])
    const tail=pulse(t,6.7,8.7,.38)*32+Math.sin(t*2.3)*5
    c.save(); c.translate(825,529+Math.sin(t*2.15)*1)
    ellipse(8,107,151,25,'#231d2a77')
    stroke(`M69 71q157 67 140 ${-51-tail}`,'#64404c',33)
    stroke(`M69 66q147 66 138 ${-51-tail}`,'#c47653',26)
    stroke(`M193 ${33-tail*.8}l17 ${-3-tail*.13}`,'#925054',7)
    ellipse(5,26,92,89,grad(-56,-39,90,109,'#eaa36e','#9d5653'))
    ellipse(-19,39,50,65,'#f5c895')
    ellipse(-50,104,40,18,'#dc976d'); ellipse(45,104,37,17,'#da9871')
    stroke('M-57 104l-1 7m13-8l-1 8M43 103l-2 7m14-6l-2 6','#a7655b',2)
    c.save(); c.translate(-6,-92); c.rotate(-.09+pulse(t,18.45,20,.55)*.05)
    fill('M-83-24q-23-73-11-97q8-6 27 12l58 53zM31-50q42-68 70-70q15 29-7 100z','#b56854')
    fill('M-75-42q-15-49-13-58l46 44zM55-51q27-42 43-52q4 20-11 53z','#eaa18c')
    ellipse(0,-1,102,76,grad(-62,-68,65,66,'#f1b57c','#c87858'))
    fill('M-15-72q14-9 31-4l-10 30zM-49-68q10-7 20-6l3 25zM26-73q13-2 23 8L34-49z','#af624e')
    stroke('M-98 -3l21 6m-17 12l20 1M94 -1l-21 4m19 13l-17 1','#a85f53',4)
    ellipse(-17,31,47,31,'#f1c797'); ellipse(21,31,39,31,'#f1c797')
    const lifted=pulse(t,7.0,8.3)
    eye(-38,-8,calm,-4,'#3a3a32',10+lifted*2); eye(29,-12,calm,-4,'#3a3a32',10)
    stroke('M-51 -14q14-4 25 0M16 -18q15-3 26 1','#925552',3)
    fill('M-16 20q14 -5 27 0q-6 11-13 13q-7-1-14-13z','#834752')
    ellipse(-2,41,11+talk*6,2.5+talk*14,'#673b49')
    stroke('M-37 29l-45-11m46 18l-47-1m113-10l46-14m-45 22l48-4','#fbe0ac',1.4)
    c.restore(); c.restore()
  }
  function leash(t) {
    c.save()
    c.globalAlpha=.52+.48*pulse(t,13.88,19.72,.48)
    stroke('M546 637q-29 14 6 23q51 12 82-4q23-11-10-15q-27-5-33 12q-7 15 36 23q32 6 48-20','#292438',10)
    stroke('M546 634q-29 14 6 23q51 12 82-4q23-11-10-15q-27-5-33 12q-7 15 36 23q32 6 48-20','#d78b73',6)
    box(671,644,18,10,4,'#e2c798')
    c.restore()
  }
  function treadmill(t) {
    const u=t-scene.cutaway.start
    rect(0,0,1280,720,grad(0,0,1280,720,'#253957','#3e315a'))
    glow(774,288,611,'#795f7855')
    for(let i=0;i<5;i++){
      const x=93+i*223
      box(x,47,177,382,74,'#95b4b133')
      box(x+8,53,161,366,68,'#5e91a07d')
      for(let j=0;j<4;j++) rect(x+23,j*50+112,126,2,'#d1dedd41')
    }
    rect(0,498,1280,222,grad(0,498,0,720,'#4c4258','#272538'))
    for(let x=-300;x<1500;x+=105) stroke(`M640 489L${x} 720`,'#84708758',2)
    stroke('M0 535h1280M0 611h1280','#71647c',2)
    ellipse(631,632,394,35,'#161a2e77')
    fill('M315 575h600l44 23q20 13-8 25H312q-40-8 3-48z','#252a3f')
    fill('M317 581h608l28 13H299z','#667483')
    box(320,596,610,8,3,'#30394e')
    c.save(); c.beginPath(); c.rect(321,583,604,12); c.clip()
    for(let j=0;j<18;j++){
      const x=330+j*38-(u*94)%38
      stroke(`M${x} 584l-9 9`,'#acbbc083',2)
    }
    c.restore()
    stroke('M821 586l65-273M881 341l-96 2','#b2b5b8',11)
    stroke('M827 584l64-266','#586679',4)
    box(850,299,102,33,10,'#2c344a')
    box(871,305,56,11,5,'#6cd1b7')
    for(let i=0;i<5;i++) rect(875+i*9,309,4,4,'#d4f0b2')
    const phase=u*tau/0.86
    const x=648+Math.sin(u*1.45)*8, y=416+Math.cos(phase*2)*4
    function leg(s, color) {
      const stride=Math.sin(phase+s), footX=x+stride*79, lift=Math.max(0,Math.cos(phase+s))*26
      const kneeX=x+stride*34+12, kneeY=y+91+lift*.2
      stroke(`M${x} ${y+15}Q${kneeX} ${kneeY-18} ${kneeX} ${kneeY}L${footX} ${574-lift}`,color,31)
      box(footX-12,568-lift,49,16,7,'#ffd9aa')
      box(footX-13,578-lift,50,5,3,'#a5a4ab')
    }
    leg(Math.PI,'#3b485c')
    leg(0,'#405a71')
    stroke(`M${x+22} ${y-88}l37 55l45 -19`,'#986f73',18)
    fill(`M${x-42} ${y+9}q-21 -87 37 -129q38 -13 57 10q26 38 3 119z`,grad(x-45,y-70,x+55,y,'#db806f','#a65066'))
    stroke(`M${x-17} ${y-85}l36 38l43 -11`,'#dfa88e',17)
    stroke(`M${x-17} ${y-84}l13 14`,'#f0ac92',26)
    ellipse(x+27,y-145,34,40,'#dfad8f',-.16)
    fill(`M${x-10} ${y-141}q-14 -59 46 -51q39 3 30 35q-23 -3 -49 -15l-8 36z`,'#494051')
    ellipse(x+46,y-146,3,4,'#4e4053')
    stroke(`M${x+42} ${y-125}q8 3 13 -1`,'#8d5e6b',2)
    for(let i=0;i<3;i++) stroke(`M${452-i*12} ${545+i*15}h${25+i*12}`,'#d8a47f80',3)
  }
  const texture = document.createElement('canvas')
  texture.width=1280; texture.height=720
  const tc=texture.getContext('2d')
  for(let i=0;i<8500;i++){
    tc.fillStyle = ['#f6cc9440','#151d3644','#f4dfaf24'][i%3]
    tc.fillRect(noise(i*7)*1280,noise(i*11)*720,1+noise(i*13)*1.4,1)
  }
  window.drawWalkies = frame => {
    const t=frame/scene.fps
    c.setTransform(canvas.width/1280,0,0,canvas.height/720,0,0)
    c.save()
    if(t>=scene.cutaway.start && t<scene.cutaway.end) {
      treadmill(t)
    } else {
      const zoom=1+.065*pulse(t,13.88,22,2.2)
      c.translate(640,430); c.scale(zoom,zoom); c.translate(-640,-430)
      room(t); leash(t); dog(t); cat(t)
    }
    c.restore()
    c.drawImage(texture,0,0)
    const v=c.createRadialGradient(640,360,250,640,360,733)
    v.addColorStop(0,'#0000'); v.addColorStop(1,'#1415288a')
    rect(0,0,1280,720,v)
    if(t<2.6){
      c.save(); c.globalAlpha=pulse(t,-.2,2.60,.66)
      letters('Walkies',67,116,49,'#ffe8b8')
      stroke('M71 132h82','#efaa7c',2)
      c.restore()
    }
  }
}
