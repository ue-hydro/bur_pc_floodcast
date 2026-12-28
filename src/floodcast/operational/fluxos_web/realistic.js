/* Floodcast "Realistic view" for the FLUXOS WebGL viewer (floodcast-owned).
 *
 * Loads by itself (since 22 Dec 2026 it is the 3-D view; the plain viewer only remains as the fallback for
 * browsers without the WebGL extensions it needs and for devices too slow for it). It draws the scene itself (index.html's render() calls
 * viewer.realisticHook once the camera is known): overcast sky and haze, the terrain picture graded for a
 * grey day, OpenStreetMap buildings with drawn house fronts and tiled roofs, trees where the satellite
 * picture shows them, the forecast water with a mirror of the town, mud colour and rain rings, and
 * falling rain when the forecast has rain. The water depth and extent are the forecast's; everything
 * else is drawn, which a label on screen says the whole time.
 * Since 26 Dec 2026: sun light and shadows of buildings and trees (computers), moving cloud shadows, mist in rain
 * and at dawn and dusk, weathered house fronts and roofs, finer terrain, and a shoreline worked out per pixel from a
 * water level field (see _levelTex), so the water edge follows the ground instead of the model's 2 m cells.
 *
 * Scene files (tools/build_realistic.py, built once per domain): <site>/realistic/meta.json,
 * buildings.bin.gz, trees.bin.gz. Loaded only when the switch is first turned on (~5 MB).
 * Lighter on phones (no mirror, fewer and nearer trees and buildings); if a device stays too slow the
 * mirror is dropped, then the view switches itself off.
 * Shaders ported from the ue-hydro website's flood card (tools/floodcast_card/fly.html).
 */
(function () {
  "use strict";
  var lang = (location.hash.match(/lang=(pt|en|es)/) || [0, "pt"])[1];
  function txt(pt, en, es) { return lang === "en" ? en : (lang === "es" ? (es || en) : pt); }
  var MOBILE = /Mobi|Android|iPhone|iPad/i.test(navigator.userAgent) || (navigator.maxTouchPoints > 1 && /Mac/.test(navigator.platform));
  var BASE = (function () {
    var m = location.pathname.match(/^(.*?\/)(?:api\/)?cycles\//);
    return m ? m[1] + "realistic/" : "data/realistic/";
  })();

  // ------------------------------------------------------------------ shaders
  var FHEAD = "#ifdef GL_FRAGMENT_PRECISION_HIGH\nprecision highp float;\n#else\nprecision mediump float;\n#endif\n";
  var HQ = MOBILE ? "" : "#define HQ\n";     // computers: sun shadows, peeling plaster, cracks, finer terrain
  var COMMON = [
    "const float PI=3.14159265;",
    "uniform float uT; uniform vec3 uEye; uniform float uClip; uniform float uDay; uniform float uStorm; uniform float uCloud; uniform float uTurb; uniform float uWL;",
    // sun (metres frame: x east, y up, z south), its strength (0 overcast/night .. 1 clear), rain now, mist, wet surfaces
    "uniform vec3 uSunL; uniform float uSunK,uRainNow,uMist,uMistZ,uWet;",
    "uniform sampler2D uSM0,uSM1; uniform mat4 uLM0,uLM1; uniform float uHasSM; uniform vec4 uSMb; uniform vec2 uSMr;",
    "float h1(vec2 p){vec3 q=fract(vec3(p.xyx)*.1031);q+=dot(q,q.yzx+33.33);return fract((q.x+q.y)*q.z);}",
    "vec2 h2(vec2 p){vec3 q=fract(vec3(p.xyx)*vec3(.1031,.1030,.0973));q+=dot(q,q.yzx+33.33);return fract((q.xx+q.yz)*q.zy);}",
    "float vn(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(h1(i),h1(i+vec2(1,0)),f.x),mix(h1(i+vec2(0,1)),h1(i+vec2(1,1)),f.x),f.y);}",
    "float fbm(vec2 p){float a=.5,s=0.;for(int i=0;i<5;i++){s+=a*vn(p);p=mat2(1.6,1.2,-1.2,1.6)*p;a*=.5;}return s;}",
    "float fb3(vec2 p){float a=.5,s=0.;for(int i=0;i<3;i++){s+=a*vn(p);p=mat2(1.6,1.2,-1.2,1.6)*p;a*=.5;}return s/.875;}",
    "vec3 sunC(){return mix(vec3(1.,.55,.30),vec3(1.,.90,.76),smoothstep(.02,.40,uSunL.y))*2.5;}",
    // sky: fair (blue with scattered cloud, as on the town webcam on a dry day) to overcast, by uCloud (forecast rain);
    // clouds lit from the sun side, the sun disc and its glow when the sky is clear
    "vec3 sky(vec3 d){float y=max(d.y,0.);vec3 c=mix(vec3(.36,.395,.425),vec3(.13,.15,.18),smoothstep(0.,.42,y));",
    " vec2 q=d.xz/(y+.16);float n=fbm(q*1.1+vec2(uT*.012,0.)),m=fbm(q*2.7+n*2.+vec2(uT*.02,3.));",
    " float k=smoothstep(.015,.13,y);c*=mix(1.,.30+1.35*mix(n,m,.45),k*(.55+.45*uStorm));",
    " float sd=max(dot(d,uSunL),0.);",
    " vec3 fc=mix(vec3(.50,.60,.68),vec3(.09,.23,.54),smoothstep(0.,.50,y));fc+=sunC()*.10*pow(sd,6.)*uSunK;",
    " float cn=mix(n,m,.45),cm=smoothstep(.60-.30*uCloud,.78-.25*uCloud,cn)*k;",
    " vec3 cl=vec3(.62,.63,.64)*(.70+.40*n)*(1.+.45*pow(sd,3.)*uSunK)-vec3(.10,.10,.09)*smoothstep(.70,.95,cn);",
    " fc=mix(fc,cl,cm*.9);c=mix(fc,c,smoothstep(.40,.85,uCloud));",
    " c+=sunC()*(smoothstep(.9994,.9998,sd)*14.+pow(sd,90.)*.5)*uSunK*(1.-cm*.9);",
    " c+=vec3(.10,.105,.10)*pow(max(dot(normalize(vec3(d.x,.0,d.z)),normalize(vec3(-.8,0.,.35))),0.),3.)*(1.-smoothstep(0.,.5,y));",
    " return c*(1.15-.15*uStorm);}",
    "vec3 haze(vec3 c,vec3 w){vec3 v=w-uEye;float d=length(v);v/=max(d,1e-3);float f=(1.-exp(-pow(d*(.00028+.00030*uStorm),1.35)))*.97;",
    " f*=mix(1.,.12,smoothstep(.04,.45,-v.y));",   // looking down from above: through less air
    " if(uRainNow>.01){float sh=smoothstep(.35,.75,vn(vec2(atan(v.z,v.x)*7.,uT*.03)))*smoothstep(300.,1500.,d);f=mix(f,min(1.,f*2.2+.15),uRainNow*sh);}",   // rain curtains in the distance
    " vec3 s=sky(normalize(vec3(v.x,max(v.y,.015),v.z)));c=mix(c,s,f);",
    // low mist over the valley floor (rain, dawn and dusk): thicker the lower both ends of the ray are
    " if(uMist>.01){float hy=max(min(w.y,uEye.y)-uMistZ,0.)*.6+max(max(w.y,uEye.y)-uMistZ,0.)*.4;float fm=uMist*(1.-exp(-d*.0030))*exp(-hy/9.);",
    "  c=mix(c,mix(vec3(.62,.64,.66),sunC()*.45,uSunK*.4)*mix(.25,1.,uDay),clamp(fm,0.,.85));}",
    " return c;}",
    "vec3 amb(vec3 n){return mix(vec3(.30,.29,.27),vec3(1.02,1.07,1.13),n.y*.5+.5)*(1.+.16*dot(n,normalize(vec3(-.8,.2,.35))));}",
    // shadows of buildings and trees from the sun (computers): two maps, near (sharp) and far
    "float upk(vec4 c){return dot(c,vec4(1.,1./255.,1./65025.,1./16581375.));}",
    "float smp(sampler2D s,vec3 q,float r,float b){vec2 p=q.xy*r-.5,i=floor(p),f=fract(p);float z=q.z-b;",
    " float a=step(z,upk(texture2D(s,(i+.5)/r))),e=step(z,upk(texture2D(s,(i+vec2(1.5,.5))/r))),g=step(z,upk(texture2D(s,(i+vec2(.5,1.5))/r))),k=step(z,upk(texture2D(s,(i+1.5)/r)));",
    " return mix(mix(a,e,f.x),mix(g,k,f.x),f.y);}",
    "float shad(vec3 w,vec3 n){",
    "#ifdef HQ",
    // both maps read every time (texture reads inside branches are unreliable on some GPUs), then chosen
    " float nl=1.-max(dot(n,uSunL),0.);",
    " vec3 q0=(uLM0*vec4(w+n*uSMb.z*(1.+nl),1.)).xyz*.5+.5,q1=(uLM1*vec4(w+n*uSMb.w*(1.+nl),1.)).xyz*.5+.5;",
    " float s0=smp(uSM0,clamp(q0,0.,1.),uSMr.x,uSMb.x*(1.+2.*nl)),s1=smp(uSM1,clamp(q1,0.,1.),uSMr.y,uSMb.y*(1.+2.*nl));",
    " vec2 e0=min(q0.xy,1.-q0.xy),e1=min(q1.xy,1.-q1.xy);float k0=smoothstep(.01,.04,min(e0.x,e0.y))*step(q0.z,1.),k1=smoothstep(0.,.08,min(e1.x,e1.y))*step(q1.z,1.);",
    " return mix(1.,mix(mix(1.,s1,k1),s0,k0),uHasSM);",
    "#endif",
    " return 1.;}",
    // moving shadows of scattered clouds on the ground
    "float cshad(vec3 w){if(uSunK<.02)return 1.;vec2 p=(w.xz+uSunL.xz/max(uSunL.y,.12)*(900.-w.y))*.0009+uT*vec2(.004,.0015);",
    " return 1.-.80*smoothstep(.56-.30*uCloud,.70-.25*uCloud,fb3(p));}",
    // ambient sky light + the sun (with its shadow); leaves let light through (wrap)
    "vec3 lit(vec3 n,float sh,float ao,float wrap){float nd=dot(n,uSunL);nd=max(mix(nd,nd*.5+.5,wrap),0.);",
    " return amb(n)*mix(1.,.34,uSunK)*ao+sunC()*nd*sh*uSunK*mix(1.,ao,.5);}",
    "vec3 outc(vec3 c){c*=.62*mix(.10,1.,uDay)*mix(1.,.80,uSunK);c=c*(2.51*c+.03)/(c*(2.43*c+.59)+.14);float l=dot(c,vec3(.3,.59,.11));",
    " c=mix(vec3(l),c,.84+.10*uSunK);c=mix(c,c*vec3(.75,.85,1.15),(1.-uDay)*.6);return pow(clamp(c,0.,1.),vec3(1./2.2));}",
    "vec3 lin(vec3 c){return c*c*(.3+.7*c);}",
    ""].join("\n");
  // metres <-> viewer world: X,Z metres from the grid centre; Y metres of elevation (heightmap datum)
  var TOWORLD = "uniform mat4 u_mvp; uniform float u_m2w, u_ky, u_zmin;\n" +
    "vec4 proj(vec3 p){return u_mvp*vec4(p.x*u_m2w,(p.y-u_zmin)*u_ky,p.z*u_m2w,1.);}\n";
  // water level field (one per flood frame, see Realistic._levelTex): 16-bit level, flag, valid
  var LVDEC = "uniform float uL0,uLs;float ldec(vec4 c){return uL0+(c.r*65280.+c.g*255.)/65535.*uLs;}\n";

  var SKY_VS = "attribute vec2 a_pos; varying vec2 q; void main(){q=a_pos;gl_Position=vec4(a_pos,.99999,1.);}";
  var SKY_FS = FHEAD + HQ + COMMON + "varying vec2 q; uniform mat4 uIV; uniform vec3 uEyeW;" +
    "void main(){vec4 a=uIV*vec4(q,1.,1.);gl_FragColor=vec4(outc(sky(normalize(a.xyz/a.w-uEyeW))),1.);}";

  var TER_VS = "attribute vec3 a_position; attribute vec2 a_texcoord; uniform mat4 u_mvp; uniform float u_m2w,u_ky,u_zmin;" +
    "varying vec3 w; varying vec2 uv;" +
    "void main(){uv=a_texcoord;w=vec3(a_position.x/u_m2w,a_position.y/u_ky+u_zmin,a_position.z/u_m2w);gl_Position=u_mvp*vec4(a_position,1.);}";
  var TER_FS = FHEAD + HQ + COMMON + LVDEC +
    "varying vec3 w; varying vec2 uv; uniform sampler2D uSat,uHm,uLa,uLb,uOr; uniform vec2 uTx,uSatTx,uGWH; uniform vec4 uOrBox; uniform float uZr,uZmin,uCell,uHasSat,uHasL,uFrac,uMs,uHasOr;" +
    "float hgt(vec2 t){vec4 h=texture2D(uHm,t);return uZmin+(h.r+h.g/256.)*uZr;}" +
    "void main(){if(w.y<uClip)discard;float d=distance(w,uEye);float near=1.-smoothstep(25.,240.,d);" +
    // the satellite picture, its pixels broken up near the eye so it does not look like enlarged squares
    " vec2 jt=(vec2(vn(w.xz*.7),vn(w.zx*.7+5.3))-.5)*uSatTx*1.6*near;" +
    " vec4 st=texture2D(uSat,uv+jt);vec3 c=uHasSat>1.5?mix(vec3(.60,.59,.55),st.rgb,st.a*.85):uHasSat>.5?st.rgb:vec3(.60,.59,.55);" +   // 2: Satellite off, a page layer on plain ground
    // the town: the 2023 DGT picture from above (25 cm), faded in over the coarser one inside its box
    " vec2 ou=(w.xz-uOrBox.xy)/(uOrBox.zw-uOrBox.xy);float ok=uHasOr*smoothstep(0.,.02,min(min(ou.x,1.-ou.x),min(ou.y,1.-ou.y)));" +
    " vec3 oc=texture2D(uOr,clamp(ou,0.,1.)).rgb;" +
    // close up, the cars and the dark shadows printed in the photo on paved grey ground are lifted towards the
    // surroundings (a blurred look-up, about 16 m), so the ground does not show smudges where nothing stands
    " if(ok>0.){vec3 ob=texture2D(uOr,clamp(ou,0.,1.),6.).rgb;float gy=1.-smoothstep(.07,.16,max(oc.r,max(oc.g,oc.b))-min(oc.r,min(oc.g,oc.b)));" +
    "  float nr=1.-smoothstep(30.,140.,d);oc=mix(oc,max(oc,ob*.97),gy*nr*.9);" +
    "  vec3 pv=vec3(dot(ob,vec3(.3,.59,.11)))*(.88+.20*fbm(w.xz*1.1))*(.93+.14*vn(w.xz*13.))*(1.-.12*smoothstep(.6,.75,fb3(w.xz*.35+1.)));oc=mix(oc,pv,gy*nr*.80);" +
    // parked cars and their (bluish) shadows on grey paved ground further off too: a pixel much darker or brighter
    // than its surroundings, where the surroundings are grey, takes the even paved tone
    "  float rt=dot(oc,vec3(.3,.59,.11))/(dot(ob,vec3(.3,.59,.11))+.02),pav=1.-smoothstep(.05,.12,max(ob.r,max(ob.g,ob.b))-min(ob.r,min(ob.g,ob.b)));" +
    "  float an=clamp(smoothstep(.88,.62,rt)+smoothstep(1.3,1.7,rt),0.,1.);oc=mix(oc,pv,an*pav*(1.-smoothstep(140.,520.,d))*.85);" +
    // nearer than ~250 m, grey ground (judged on the pixel itself: the wide look-up picks up the roofs) loses the photo altogether: whole rows of parked cars
    // darken even the blurred look-up, so the tone comes from a wider one (about 64 m), kept in a paved range
    "  vec3 o8=texture2D(uOr,clamp(ou,0.,1.),8.).rgb;float veg=smoothstep(.0,.035,oc.g-max(oc.r,oc.b))+smoothstep(.06,.12,oc.r-oc.b);" +
    "  vec3 p8=vec3(clamp(dot(o8,vec3(.3,.59,.11))*1.08,.34,.62))*(.88+.20*fbm(w.xz*1.1))*(.93+.14*vn(w.xz*13.))*(1.-.10*smoothstep(.6,.75,fb3(w.xz*.35+1.)));" +
    "  float pvs=1.-smoothstep(.09,.17,max(oc.r,max(oc.g,oc.b))-min(oc.r,min(oc.g,oc.b)));oc=mix(oc,p8,pvs*(1.-clamp(veg,0.,1.))*(1.-smoothstep(70.,260.,d))*.95);" +
    // tree crowns and their shadows printed in the photo lay flat on the ground as near-black patches under the 3-D trees
    // (which bring their own crowns and sun shadows): dark coloured pixels take the ground under trees, dry grass and
    // leaf litter, keeping a little of the photo's variation
    "  float lo=dot(oc,vec3(.3,.59,.11)),cn=smoothstep(.24,.12,lo)*(1.-pvs*(1.-clamp(veg,0.,1.)));" +
    "  vec3 lt=mix(vec3(.42,.39,.27),vec3(.31,.34,.21),fbm(w.xz*.45+2.))*(.86+.28*vn(w.xz*3.7))*(.92+.16*vn(w.xz*19.));" +
    "  oc=mix(oc,lt*(.75+.5*lo/.24),cn*(1.-smoothstep(160.,650.,d))*.80);}" +
    " c=mix(c,oc,ok);near*=1.-.65*ok;" +
    " float gr=clamp((c.g-max(c.r,c.b)*.96)*9.,0.,1.),br=clamp((c.r-c.b)*5.,0.,1.)*(1.-gr);" +   // vegetation / bare soil
    " c=lin(c);float l=dot(c,vec3(.3,.59,.11));c=mix(vec3(l),c,.72);c=c/(1.+.9*l)*1.02;" +   // sunny picture under a grey sky
    // rice fields and other dark flat crops outside the town picture: the satellite shows them deep summer green, but
    // floods come in the wet season, when they are stubble, mud and standing water: olive-brown, with faint rows (inside the
    // town picture only on the low floodplain: green lots and gardens up in the town are not paddies)
    " float pdy=mix(1.,gr*smoothstep(6.,3.5,w.y),ok)*smoothstep(.10,.04,l)*(1.-smoothstep(.02,.06,abs(hgt(uv+vec2(uTx.x,0.))-hgt(uv))+abs(hgt(uv+vec2(0.,uTx.y))-hgt(uv))));" +
    " c=mix(c,vec3(.055,.050,.036)*(.85+.3*fbm(w.xz*.08))*(.9+.2*vn(vec2(w.x*.9+w.z*.15,w.z*.05))),pdy*.55);" +
    " c+=.045*(1.-smoothstep(0.,.06,l))*vec3(.9,1.,1.05)*(1.-uSunK*.5);" +                   // lift the baked sun shadows
    " c*=1.+near*(.30*(fbm(w.xz*3.1)-.5)+.20*(vn(w.xz*17.)-.5));" +
    " vec3 n=normalize(vec3(hgt(uv-vec2(uTx.x,0.))-hgt(uv+vec2(uTx.x,0.)),2.*uCell,hgt(uv-vec2(0.,uTx.y))-hgt(uv+vec2(0.,uTx.y))));" +
    "\n#ifdef HQ\n" +
    " if(near>0.){c*=1.+near*gr*(.40*(fbm(w.xz*1.2+3.)-.5)+.30*(vn(w.xz*41.)-.5));" +               // grass: clumps and blades
    "  c=mix(c,c*vec3(1.10,1.0,.72),near*gr*smoothstep(.52,.70,fbm(w.xz*.31))*.6);" +              // dry yellow patches
    "  c*=1.+near*br*.30*(vn(w.xz*23.)-.5);" +                                                        // soil clods
    "  n=normalize(n+near*vec3(vn(w.xz*2.3)-.5,0.,vn(w.zx*2.3+4.)-.5)*(.10+.25*gr));}" +
    "\n#endif\n" +
    " c=mix(c,c*vec3(.82,.76,.70),smoothstep(.93,.80,n.y)*.5);" +                                    // steep banks: bare earth
    " float grey=1.-smoothstep(.02,.10,max(c.r,max(c.g,c.b))-min(c.r,min(c.g,c.b)));c*=.70;" +
    // wet ground at the water's edge (just above the forecast water level) and under shallow water
    " float wb=0.,L0w=-1e4;if(uHasL>.5){vec2 gi=floor(floor(uv*(1./uTx-1.)+.5)/uMs+.5),gt=(gi+.5)/uGWH;vec4 a=texture2D(uLa,gt),b=texture2D(uLb,gt);" +
    "  float L=a.a>.5&&b.a>.5?mix(ldec(a),ldec(b),uFrac):a.a>.5?ldec(a):b.a>.5?ldec(b):-1e4;" +
    "  wb=(1.-smoothstep(.03,.30+.25*vn(w.xz*.9),w.y-L))*step(L-3.,w.y);L0w=L;}" +
    " c*=1.-.26*wb*step(L0w,w.y);" +
    // steep banks right at the river (bridge abutments, the carved channel): rock revetment (riprap), wet and dark
    // below the tide line; it also hides the terraces of the carved 2 m channel
    " if(L0w>-1e3&&n.y<.93&&w.y-L0w<3.5){vec2 rp=vec2(dot(w.xz,vec2(.8,.6)),w.y*1.4+dot(w.xz,vec2(-.6,.8))*.35)*1.7;vec2 ri=floor(rp),rf=fract(rp)-.5;" +
    "  float jn=1.-smoothstep(.015,.07,abs(vn(rp*1.1)-.5))*.0-smoothstep(.07,.015,abs(vn(rp*1.1)-.5))-.6*smoothstep(.05,.01,abs(vn(rp*2.3+5.)-.5));" +   // joints between rocks
    "  float ro=vn(rp*.55+9.);vec3 rc=mix(vec3(.30,.29,.26),vec3(.44,.42,.37),ro)*(.80+.25*fbm(rp*3.))*clamp(jn,.35,1.);rc*=mix(.55,1.,smoothstep(0.,1.2,w.y-L0w));" +
    "  c=mix(c,rc*.75,(1.-smoothstep(.86,.93,n.y))*(1.-smoothstep(2.5,3.5,w.y-L0w))*.85);}" +
    // low-tide mud: flat ground the tide has just left, grey-brown and wet (the level field reaches it, see LV_DIL)
    " float md=(1.-smoothstep(.05,.50+.30*vn(w.xz*.7),w.y-L0w))*step(L0w,w.y)*smoothstep(.85,.97,n.y);" +
    " c=mix(c,vec3(.105,.092,.074)*(.75+.5*fbm(w.xz*.6)),md*.55);wb=max(wb,md*.55);" +
    // bare soil, dry grass and scrub in the town picture came out about half as bright as photographed (next to bright
    // roofs and paving they read as black): lift them back towards the photo
    " c*=1.+ok*(1.-grey)*(1.-wb)*(.38+.20*gr);" +
    // grass seen from close by read as one flat dark carpet: patches of greener and drier grass (metres to tens of
    // metres, as mown lawns, meadows and verges look in winter) and a little paler outside the town photo
    " float pz=gr*(1.-wb)*(1.-smoothstep(40.,500.,d));" +
    " c*=1.+pz*((fbm(w.xz*.09)-.5)*.55+(vn(w.xz*.6)-.5)*.22)+gr*(1.-ok)*(1.-wb)*.16;" +
    " c=mix(c,vec3(.36,.33,.20)*(.8+.4*vn(w.xz*.3))*(.7+.6*dot(c,vec3(.33))/max(.05,dot(vec3(.36,.33,.20),vec3(.33)))*.5),pz*smoothstep(.55,.78,fbm(w.xz*.035+3.1))*.35);" +
    " float sh=shad(w,n)*cshad(w);c*=lit(n,sh,1.,0.);vec3 v=normalize(uEye-w);" +
    // fields and stubble seen at a low angle: the light scattered by blades and straw makes them paler (sheen),
    // so dark crops and rice fields do not go black towards the horizon
    " c+=lit(vec3(0,1,0),sh,1.,0.)*vec3(.95,.97,.90)*(gr*.10+br*.05+.02)*pow(1.-max(dot(n,v),0.),4.);" +
    " float pud=max(smoothstep(.50,.66,fbm(w.xz*.23))*grey*uStorm,wb*.22);" +
    " vec3 r=reflect(-v,normalize(n+vec3(vn(w.xz*2.+uT)-.5,0.,vn(w.zx*2.-uT)-.5)*.05));" +
    " float f=.03+.97*pow(1.-max(dot(n,v),0.),5.);c=mix(c,sky(vec3(r.x,abs(r.y),r.z)),clamp(f*(.25+.75*pud)*max(grey,wb)*(.4+.6*max(uStorm,wb)),0.,.8));" +
    // the edge of the modelled ground dissolves into the haze of the horizon (seen from the flyover's high views)
    " float eg=min(min(uv.x,1.-uv.x)/uSatTx.x,min(uv.y,1.-uv.y)/uSatTx.y),ef=(1.-smoothstep(0.,550.,eg))*smoothstep(300.,1200.,d);" +
    " vec3 hc=haze(c,w);vec3 vv=normalize(w-uEye);hc=mix(hc,sky(normalize(vec3(vv.x,max(vv.y,.015),vv.z))),ef);" +
    " gl_FragColor=vec4(outc(hc),1.);}";

  // buildings and trees share one fragment shader (material: 0 wall, 1 tiles, 1.5 flat roof, 2 trunk/eave, 3 leaves)
  var CITY_FS_BODY =
    "varying vec3 w,N,tc,tf; varying vec2 q; varying float mt;" +
    "uniform sampler2D uVel,uVel2,uHm,uSign,uOr,uLay; uniform float uFrac,uHmax,uZr,uZmin,uHasOr,uImp,uHasLay; uniform vec2 uSpan; uniform vec4 uOrBox;" +
    "float bx(vec2 p,vec2 a,vec2 b,vec2 f){vec2 s=smoothstep(a-f,a+f,p)*(1.-smoothstep(b-f,b+f,p));return s.x*s.y;}" +
    "float lev(vec3 p){vec2 t=vec2(p.x/uSpan.x+.5,p.z/uSpan.y+.5);vec4 a=texture2D(uVel,t),b=texture2D(uVel2,t);" +
    " float dp=mix(a.b*step(.5,a.a),b.b*step(.5,b.a),uFrac)*uHmax;if(dp<.02)return -1e4;vec4 h=texture2D(uHm,t);return uZmin+(h.r+h.g/256.)*uZr+dp;}" +
    // flooded-buildings analysis (button in the 3-D view): every building a see-through shell with dark edges, coloured
    // by the water depth next to it at the time shown, in the classes of the 2-D Buildings layer; the water line drawn
    // on the facade. Depth = the most found just outside the walls (both sides, the DEM has no buildings) and in a
    // ring 4.5 m around the point (roofs), as a level above the building's ground. uImp 1: opaque pass without the shells; 2: the shells, after the water.
    "vec4 impc(vec3 n){vec3 o=vec3(n.x,0.,n.z);float ol=length(o);o=ol>.3?o/ol:vec3(0.);" +
    " vec3 P[8];P[0]=w+o*1.5;P[1]=w-o*1.5;for(int k=0;k<6;k++){float a=float(k)*1.0472+.4;P[k+2]=w+vec3(cos(a),0.,sin(a))*4.5;}" +
    // the water level next to the building against the building's own ground (wall: its foot; roof: the bare-earth DEM
    // under it), so the river beside a quay does not count, only water standing above the building's ground
    " vec2 tg=vec2(w.x/uSpan.x+.5,w.z/uSpan.y+.5);vec4 hg=texture2D(uHm,tg);float base=mt<.5?w.y-q.y:uZmin+(hg.r+hg.g/256.)*uZr;" +
    " float lw=-1e4;for(int k=0;k<8;k++)lw=max(lw,lev(P[k]));float d=max(0.,lw-base);" +
    " vec3 cc=d<.10?vec3(.78,.80,.83):d<.5?vec3(1.,.894,.361):d<1.?vec3(1.,.569,0.):vec3(.878,0.,.302);float wetb=step(.10,d);" +
    // the buildings keep their full 3-D look (Diogo, 27-28 Dec 2026), with their outline drawn and a see-through cover by the
    // water next to the walls, in the classes of the 2-D Buildings layer: blue under 10 cm, yellow 0.1-0.5 m, orange
    // 0.5-1 m, red over 1 m; every flooded class blinks (Diogo, 28 Dec 2026); the water line drawn on the facades
    " float eg=0.,bl=.5+.5*sin(uT*5.);" +
    " if(mt<.5){float H=floor(tf.z/1000.+.0001)/10.,L=mod(tf.z,1000.),x=q.x*L,y=q.y,ex=fwidth(x)*1.3+.02,ey=fwidth(y)*1.3+.02;" +
    "  eg=max(max(1.-step(ex,x),1.-step(ex,L-x)),max(1.-step(ey,y),1.-step(ey,H-y)));" +
    "  float wl=1.-smoothstep(0.,fwidth(w.y)*1.5+.01,abs(w.y-lw));if(wetb>.5&&wl>.01&&eg<.5)return vec4(1.,1.,1.,.95*wl);}" +
    " else eg=1.-step(fwidth(q.y)*1.3+.03,q.y);" +
    " float k=d<.10?0.:d<.5?1.:d<1.?2.:3.,bk=k>.5?.45+.55*bl:1.;" +
    " vec3 col=k<.5?vec3(.16,.42,.86):k<1.5?vec3(1.,.86,.16):k<2.5?vec3(1.,.52,.0):vec3(.92,.08,.12);" +
    " if(eg>.5)return k<.5?vec4(.70,.85,1.,.85):vec4(mix(col,vec3(1.),.45*bl),.95);" +
    " float al=k<.5?(mt<.5?.30:.26):(mt<.5&&w.y<lw?.62:.48)*bk;" +
    " return vec4(col,al);}" +
    // flooded-streets analysis (its own button): every street surface tinted by the water standing on it at the time shown,
    // in the same classes and colours as the flooded buildings (blue dry, yellow, orange, red over 1 m; wet classes blink)
    "vec4 strc(){vec2 tg=vec2(w.x/uSpan.x+.5,w.z/uSpan.y+.5);vec4 hg=texture2D(uHm,tg);float base=uZmin+(hg.r+hg.g/256.)*uZr;" +
    " float d=max(0.,lev(w)-base),bl=.5+.5*sin(uT*5.),k=d<.10?0.:d<.5?1.:d<1.?2.:3.;" +
    " vec3 col=k<.5?vec3(.16,.42,.86):k<1.5?vec3(1.,.86,.16):k<2.5?vec3(1.,.52,.0):vec3(.92,.08,.12);" +
    " return vec4(k>.5?mix(col,vec3(1.),.25*bl):col,k<.5?.34:.80*(.55+.45*bl));}" +
    // irregular hand-laid stones (calcada, granite setts): cells of a jittered grid, the nearest centre wins;
    // returns (gap to the next stone in cell units, stone id)
    "vec3 stones(vec2 g){vec2 ip=floor(g),fp=fract(g);float d1=8.,d2=8.;vec2 id=ip;" +
    " for(int j=-1;j<=1;j++)for(int i=-1;i<=1;i++){vec2 o=vec2(float(i),float(j)),r=o+.12+.76*h2(ip+o)-fp;float d=dot(r,r);if(d<d1){d2=d1;d1=d;id=ip+o;}else if(d<d2)d2=d;}" +
    " return vec3(sqrt(d2)-sqrt(d1),id);}" +
    "void main(){if(w.y<uClip)discard;vec3 n=normalize(N),v=normalize(uEye-w);" +
    " if(uImp>2.5){if(mt<3.9||mt>4.5)discard;gl_FragColor=strc();return;}" +
    " if(uImp>1.5){if(mt>1.75)discard;vec4 ic=impc(n);if(ic.a<=0.)discard;gl_FragColor=ic;return;}" +
    " vec3 c,em=vec3(0.);float glass=0.,ao=1.,wet=.06,wrap=0.;float dE=distance(w,uEye);vec4 sg=texture2D(uSign,clamp(q,0.,1.));vec2 ou=(w.xz-uOrBox.xy)/(uOrBox.zw-uOrBox.xy);float ok=uHasOr*smoothstep(0.,.02,min(min(ou.x,1.-ou.x),min(ou.y,1.-ou.y)));vec3 orc=lin(texture2D(uOr,clamp(ou,0.,1.)).rgb);vec3 dpx=dFdx(w),dpy=dFdy(w);vec2 dux=dFdx(q),duy=dFdy(q);vec3 Tg=normalize(dpx*duy.y-dpy*dux.y+1e-6);" +
    " if(mt<.5){" +   // plastered wall (Alcacer photos: mostly bright white; trims painted; iron balconies), weathered
    "  float nb=floor(tf.x+.01),fl=fract(tf.x+.01)>.25?1.:0.,hs=tf.y,H=floor(tf.z/1000.+.0001)/10.,L=mod(tf.z,1000.),x=q.x*L,y=q.y;vec2 fw=vec2(fwidth(x),fwidth(y))*.6+.004;" +
    "  float age=fract(hs*7.13),wear=.22+.78*age*age;" +   // 0 freshly painted .. 1 old and worn, per house
    "  c=hs<.62?vec3(.80,.79,.76):hs<.70?vec3(.80,.72,.52):hs<.76?vec3(.80,.62,.30):hs<.81?vec3(.78,.60,.57):hs<.84?vec3(.66,.62,.72):hs<.88?vec3(.66,.74,.63):hs<.94?vec3(.70,.70,.69):vec3(.60,.68,.76);if(fl>.5)c=vec3(.74,.74,.73);" +
    "  c*=mix(vec3(1.),vec3(1.02,.99,.93),age*.6);" +    // old lime wash yellows
    "  float a=fbm(vec2(x*.7+hs*90.,y*.45)),st=fbm(vec2(x*2.6+hs*40.,y*.16));c*=.84+.22*a;c*=.92+.16*fb3(vec2(x*.21+hs*31.,y*.28));" +
    "  c*=1.-(nb>.5?.26:.12)*smoothstep(.48,.78,st)*smoothstep(0.,H,y)*(.4+.6*uStorm);c*=1.-.22*exp(-max(y,0.)*1.3);" +
    // rain and soot streaks running down from the eaves, greener on north fronts
    "  float sk=vn(vec2(x*3.1+hs*21.,y*.09))*vn(vec2(x*7.7,y*.22+hs*3.)),nf=smoothstep(-.15,-.75,n.z);" +
    "  float rs=smoothstep(.12,.55,sk)*smoothstep(H*.15,H,y+.8*vn(vec2(x*1.3,hs)))*wear*(nb>.5?1.:.45);c*=1.-.30*rs;c=mix(c,c*vec3(.80,.87,.78),nf*wear*(.35+.4*rs));" +
    // rising damp: an irregular dark band at the foot of the wall with a pale salt line on top; street splash
    "  float dh=.30+.95*wear*fb3(vec2(x*.45+hs*9.,1.7)),dmp=1.-smoothstep(dh-.20,dh+.06,y);" +
    "  c=mix(c,c*vec3(.64,.66,.58),dmp*(.35+.45*wear));c=mix(c,vec3(.82,.81,.77),.22*wear*(smoothstep(dh-.06,dh,y)-smoothstep(dh,dh+.07,y)));" +
    "  c*=1.-.16*(1.-smoothstep(.04,.42,y))*(.5+.5*vn(vec2(x*3.,y*5.)));" +
    "\n#ifdef HQ\n" +
    "  if(fl<.5){float pp=fb3(vec2(x*.85+hs*57.,y*.95))+.20*(1.-smoothstep(0.,1.6,y))+.12*(1.-smoothstep(0.,.9,min(x,L-x))),th=1.10-.36*wear;" +   // fallen plaster
    "   vec3 sn=fract(hs*91.)<.4?vec3(.56,.33,.22)*(.78+.35*h1(floor(vec2(x/.24+floor(y/.075)*.5,y/.075)))):vec3(.55,.50,.43)*(.70+.45*vn(vec2(x*5.,y*7.)));" +
    "   float pe=smoothstep(th,th+.025,pp),rg=smoothstep(th-.045,th,pp)-pe;c=mix(c,c*.70,rg*.85);c=mix(c,sn,pe);" +
    "   float cr=abs(vn(vec2(x*1.6,y*1.1)+fb3(vec2(x,y)*.6)*2.)-.5);c*=1.-.40*(1.-smoothstep(.005,.005+fw.x*1.5,cr))*wear*smoothstep(.45,.7,a);}" +   // hairline cracks
    "\n#endif\n" +
    "  float bh=fract(hs*17.3),r3=fract(hs*53.1),rq=fract(hs*31.7);bool hb=fl<.5&&bh<.62;vec3 bc=bh<.26?vec3(.14,.26,.50):bh<.46?vec3(.74,.52,.14):bh<.58?vec3(.42,.42,.40):vec3(.42,.14,.10);" +
    "  bc*=mix(1.,.80,wear)*(.85+.3*vn(vec2(x*1.7,y*4.)));" +   // faded, scuffed base band
    "  vec3 tc2=hb?bc:(r3<.7?vec3(.86,.85,.82):vec3(.66,.64,.60));tc2*=1.-.10*wear;" +   // trims: the base-band colour, or white / stone mouldings
    "  vec3 jc=r3<.35?vec3(.12,.26,.17):r3<.62?vec3(.86,.86,.84):r3<.88?vec3(.28,.16,.09):vec3(.14,.22,.40);jc=mix(jc,jc*vec3(.85,.82,.78),wear);" +   // window joinery, weathered
    "  if(hb)c=mix(c,bc*(.8+.3*a),1.-smoothstep(.85-fw.y,.85+fw.y,y));" +
    "  if(fl<.5&&rq<.55){float qd=min(x,L-x);c=mix(c,tc2*(.9+.15*a),1.-smoothstep(.32-fw.x,.32+fw.x,qd));}" +   // corner quoins
    "  if(fl<.5){float cy=H-y;c=mix(c,tc2*1.02,1.-smoothstep(.40-fw.y,.40+fw.y,cy));c*=1.-.30*smoothstep(.40,.50,cy)*(1.-smoothstep(.50,.70,cy));}" +   // cornice + shadow
    "  if(fl<.5&&rq>.30){float px=min(x,L-x)-.24;float pw=1.-smoothstep(.045,.045+fw.x,abs(px));" +   // downpipe at one corner and its stain
    "   c*=1.-.28*(1.-smoothstep(.05,.30,abs(px)))*(1.-pw)*wear*smoothstep(1.2,0.,y);c=mix(c,vec3(.30,.29,.28)*(.75+.5*smoothstep(-.045,.045,px)),pw*step(y,H-.4));}" +
    "  if(nb>.5&&L/nb>1.7){float bay=floor(q.x*nb),cx=(fract(q.x*nb)-.5)*L/nb,f=floor(y/3.05),fy=y-f*3.05;float ok=step(f*3.05+2.75,H)*step(0.,y);" +
    "   float r=h1(vec2(bay+hs*771.,f+hs*133.)),r2=h1(vec2(bay*3.+hs*51.,f*7.+hs*313.));" +
    "   float hw=fl>.5?min(1.,L/nb*.36):min(.46,L/nb*.26);vec2 A=vec2(-hw,.90),B=vec2(hw,2.45);bool door=f<.5&&r>.55&&fl<.5;if(door)A.y=-1.;bool bal=f>.5&&r2>.66&&fl<.5;if(bal)A.y=.05;" +
    "   if(ok>.5&&!(r<.07)){" +
    "    if(!door&&!bal&&fl<.5){float bl=A.y-fy;c*=1.-.38*wear*step(0.,bl)*exp(-bl*1.4)*(1.-smoothstep(.6,1.05,abs(cx)/hw))*(.45+.55*vn(vec2(cx*13.,fy*.7+bay)));" +   // dirt washed down from the sill
    "     float sl=bx(vec2(cx,fy),vec2(-hw-.12,A.y-.20),vec2(hw+.12,A.y-.12),fw);c=mix(c,vec3(.76,.74,.70)*(.80+.25*a)*(1.-.15*wear),sl);" +   // stone sill
    "     c*=1.-.30*bx(vec2(cx,fy),vec2(-hw-.10,A.y-.34),vec2(hw+.10,A.y-.20),fw);}" +
    "    float fr=bx(vec2(cx,fy),A-vec2(.14,door?0.:.14),B+.14,fw),in_=bx(vec2(cx,fy),A,B,fw);" +
    // the glass sits 16 cm back in the wall: seen at an angle, the side and top of the opening show
    "    vec2 shv=clamp(vec2(dot(-v,Tg),-v.y)/max(dot(v,n),.15)*.16,-.3,.3);float inG=bx(vec2(cx,fy)+shv,A,B,fw)*in_,rv=in_-inG;" +
    "    vec3 fc=fl>.5?vec3(.60,.58,.54):tc2;" +
    "    c=mix(c,fc,fr*.92);float mull=(1.-smoothstep(.03,.03+fw.x*1.5,abs(cx)-.02))+(1.-smoothstep(.03,.03+fw.y*1.5,abs(fy-(B.y-.55))-.015));vec3 gc=vec3(.030,.034,.038);" +
    "    if(door){gc=r2<.4?vec3(.13,.065,.035):r2<.7?vec3(.05,.11,.075):vec3(.26,.25,.24);gc*=.85+.3*vn(vec2(cx*9.,fy*2.));glass=0.;}" +
    "    else if(r2<.28){gc=jc*(.80+.20*step(.5,fract(fy*9.)))*(.85+.3*vn(vec2(cx*7.,fy*3.)));}" +   // closed shutters, flaking
    "    else if(r2<.42){float sh2=B.y-(B.y-A.y)*(.25+.45*fract(r*13.));if(fy>sh2){gc=vec3(.80,.79,.75)*(.82+.18*step(.5,fract(fy*14.)));glass=0.;}else{glass=inG*.9;}}" +   // roller shutter part way down (estore)
    "    else{glass=inG*.9;float cu=step(.45,fract(r*7.3))*(1.-smoothstep(hw*.25,hw*.45,abs(cx)-hw*.35));gc=mix(gc,vec3(.40,.38,.34)*(.8+.3*vn(vec2(cx*25.,0.))),cu*.6);glass*=1.-cu*.5;" +   // net curtains
    "     gc=mix(gc,jc,clamp(mull,0.,1.)*.85);if(r>.90||(r>.55&&uDay<.5))gc+=vec3(.75,.44,.17)*.85*smoothstep(-.4,.9,fy-1.1)*(1.+2.5*(1.-uDay));}" +
    "    c=mix(c,gc,inG);c=mix(c,c*vec3(.60,.59,.57),rv);c*=1.-.45*inG*smoothstep(B.y-.28,B.y,fy);" +
    "    if(!door&&!bal&&fl<.5&&fract(r2*29.)<.18){float fb=bx(vec2(cx,fy),vec2(-hw-.04,A.y-.02),vec2(hw+.04,A.y+.20),fw);" +   // flower box on the sill
    "     float fl2=bx(vec2(cx,fy),vec2(-hw+.02,A.y+.20),vec2(hw-.02,A.y+.36),fw)*step(.35,vn(vec2(cx*18.,fy*14.)));" +
    "     c=mix(c,vec3(.42,.22,.12),fb);c=mix(c,mix(vec3(.12,.28,.10),vec3(.70,.06,.08),step(.6,vn(vec2(cx*30.,fy*25.)))),fl2);glass*=max(0.,1.-fb-fl2);}" +
    "    if(bal){float rb=bx(vec2(cx,fy),vec2(-hw-.18,0.),vec2(hw+.18,1.02),fw);float bars=1.-smoothstep(.012,.012+fw.x,abs(fract(cx/.11)-.5)*.11);" +   // iron balcony
    "     float rail=1.-smoothstep(.03,.03+fw.y,abs(fy-1.)),low=1.-smoothstep(.03,.03+fw.y,abs(fy-.12));float iron=rb*clamp(bars*step(.12,fy)+rail+low,0.,1.);" +
    "     c=mix(c,vec3(.05,.05,.055),iron*.95);glass*=1.-iron;c=mix(c,vec3(.72,.71,.68),bx(vec2(cx,fy),vec2(-hw-.26,-.07),vec2(hw+.26,.07),fw));" +
    "     c*=1.-.25*wear*bx(vec2(cx,fy),vec2(-hw-.2,-.9),vec2(hw+.2,-.07),fw)*smoothstep(-.9,-.07,fy)*vn(vec2(cx*11.,fy));}}}" +   // rust run below the balcony
    "  ao=.72+.28*smoothstep(0.,2.4,H-y);ao*=.80+.20*smoothstep(0.,4.,y);" +
    "  n=normalize(n+vec3(vn(vec2(x*.6,y*.6)+hs)-.5,0.,vn(vec2(y*.6,x*.6)-hs)-.5)*.05);" +   // walls not perfectly flat
    "  float lv=lev(w-vec3(n.x,0.,n.z)*1.2);c*=1.-.42*(1.-smoothstep(lv+.05,lv+.55+.3*a,w.y));" +   // wet line at the forecast water level
    " }else if(mt<1.25){" +   // clay tiles: uneven rows, odd replaced tiles, lichen, moss in the gutters on the north side
    "  float fa=fwidth(q.x),fu=fwidth(q.y);float qy=q.y+.05*vn(vec2(q.x*.45,q.y*.2));c=tc;float sd=fbm(w.xz*.9);vec2 ti=floor(vec2(q.x/.24,qy/.40));float tl=h1(ti);float kf=1.-smoothstep(.05,.20,max(fa,fu));" +
    "  c=lin(c*1.02);c*=.72+.52*sd;c*=mix(1.,.72+.56*tl,.35+.4*kf);c=mix(c,vec3(.085,.085,.060),.50*smoothstep(.50,.80,fbm(w.zx*.55+7.)));" +
    "  c=mix(c,lin(vec3(.80,.40,.20)),step(.95,h1(ti+3.7))*kf*.55);c=mix(c,c*vec3(.55,.52,.48),step(.97,h1(ti+9.1))*kf*.7);" +
    "  float rd=.5+.5*cos(q.x/.24*2.*PI),nn=smoothstep(.05,.55,-n.z);c*=mix(1.,.55+.62*rd,kf);c*=mix(1.,.78+.30*fract(qy/.40),1.-smoothstep(.06,.30,fu));c*=.86;wet=.30*uStorm+.25*uWet;" +
    "  float lc=smoothstep(.70,.78,vn(w.xz*2.9+7.))*.6+smoothstep(.74,.80,vn(w.xz*6.3+2.))*.6;c=mix(c,lin(vec3(.62,.60,.50)),clamp(lc,0.,1.)*.22);" +
    "  c=mix(c,vec3(.045,.055,.025),(1.-rd)*kf*nn*.55*smoothstep(.35,.65,fbm(w.xz*.7+1.)));" +
    "  c=mix(c,orc*1.25*mix(1.,.80+.36*rd,kf*.7),.55*ok*smoothstep(.03,.12,orc.r-orc.b)*mix(.30,1.,smoothstep(25.,120.,dE)));" +   // the roof as photographed (DGT 2023), where the picture shows tiles; close up mostly the tiles themselves (the 25 cm photo is only blotches there)
    "  n=normalize(n+vec3(vn(w.xz*5.)-.5,0.,vn(w.zx*5.)-.5)*.10);" +
    " }else if(mt<1.75){c=lin(tc)*.8;c*=.75+.5*fbm(w.xz*.6);c=mix(c,c*vec3(.70,.74,.66),smoothstep(.55,.75,fbm(w.xz*.25+9.))*.6);wet=.5*max(uStorm,uWet);float pd=smoothstep(.5,.62,fbm(w.xz*.35+3.))*max(uStorm,uWet);wet+=.4*pd;c*=1.-.35*pd;c=mix(c,orc*1.1,.75*ok);" +
    " }else if(mt<2.5){c=tc*(.84+.16*n.y);ao=.92;wet=.1;" +   // plain paint / concrete (bridges, eaves, furniture), weathered:
    "  c*=.88+.22*fbm(w.xz*.35+w.y*.6);" +                                                               // blotchy grime
    "  c*=1.-.12*smoothstep(.55,.9,vn(vec2(dot(w.xz,vec2(.7,.7))*9.,w.y*.8)))*(1.-abs(n.y));" +           // streaks down the sides
    "  float stl=step(max(tc.r,tc.b)+.02,tc.g),rs=smoothstep(.60,.80,fbm(w.xz*1.7+w.y*2.3+n.xz*3.))*stl;" + // painted steel: rust blooms
    "  c=mix(c,vec3(.26,.14,.07)*(.6+.5*vn(w.xz*9.+w.y*7.)),rs*.5);c=mix(c,c*vec3(1.05,1.,.92)+.015,stl*.25*(1.-rs));" +
    " }else if(mt<2.9){float yy=w.y,hz=dot(w.xz,vec2(.71,.71))+dot(w.xz,vec2(.71,-.71))*.6,cr=fract(yy/.85);" +   // masonry: rammed-earth courses, weathering
    "  c=tc*(.80+.30*fbm(vec2(hz*.8,yy*1.6)));c*=1.-.20*(1.-smoothstep(0.,.07,cr));c*=1.-.16*smoothstep(.55,.8,fbm(vec2(hz*2.2,yy*.25)));ao=.85;wet=.08;" +
    " }else if(mt<3.5){" +   // leaves
    "  vec2 u=q-.5;float an=atan(u.y,u.x),rr=length(u);float k=.34+.09*sin(an*4.+tc.x*90.)+.09*sin(an*11.+tc.y*160.);if(rr>k||vn(q*9.+tc.xy*190.)<.36+.52*clamp((mt-3.)/.3,0.,1.))discard;" +   // winter: few leaves left
    "  c=tc*tc*2.6*(.72+.55*vn(q*9.+tc.yz*70.));c=mix(c,vec3(dot(c,vec3(.33))),.12);ao=1.;wet=.025;n=normalize(n);wrap=1.;" +
    " }else if(mt<3.9){if(reedA(q,tc.x*31.+tc.z*17.)<.5)discard;" +   // reeds: olive at the foot, winter straw above, darker seed heads
    "  float rs=rdh(floor(q.x*19.+(tc.x*31.+tc.z*17.)*7.)*2.3);c=mix(vec3(.060,.068,.032),mix(vec3(.30,.25,.14),vec3(.22,.20,.11),rs),smoothstep(.05,.6,q.y));" +
    "  c=mix(c,vec3(.16,.12,.08),step(.82,q.y)*.6);c*=tc*(.85+.3*rs);ao=.55+.45*q.y;wet=.03;wrap=1.;" +
    " }else if(mt<4.5){float sf=floor(tc.x+.01),hw=tc.y,al=q.x,ac=q.y;float fa=fwidth(al)+fwidth(ac)+1e-4;ao=1.;float sw=max(uStorm,uWet);" +   // street surfaces (realistic_roads.py)
    "  if(sf<.5){c=vec3(.15,.15,.16)*(.82+.30*fbm(w.xz*1.1))*(.9+.2*vn(w.xz*11.));c*=1.+.18*smoothstep(.62,.82,fbm(w.xz*.12+4.));wet=.22+.55*sw;" +   // asphalt, patched and stained
    "   c*=1.-.25*smoothstep(.62,.70,fb3(w.xz*.35+1.));c=mix(c,vec3(.22,.22,.22),smoothstep(.70,.72,fb3(w.xz*.18+6.))*.6);" +
    "   if(tc.z>.5){float k=(1.-smoothstep(.03,.03+fa*.7,abs(ac)-.06))*step(.45,fract(al/7.));float e=1.-smoothstep(.03,.03+fa*.7,abs(abs(ac)-(hw-.4))-.06);c=mix(c,vec3(.78,.78,.74)*(.75+.3*vn(w.xz*3.)),clamp(k+e,0.,1.)*.85*(1.-.5*smoothstep(.5,.8,fb3(w.xz*.6))));}" +
    // wear: polished tyre tracks, oil drips down the middle of the lanes, cracks, manhole covers and kerb drains
    "   float lc=abs(abs(ac)-hw*.5),tk=(1.-smoothstep(.25,.45,abs(lc-.78)))*step(1.6,hw);c*=1.-.16*tk;wet+=.12*tk;" +
    "   c*=1.-.35*smoothstep(.70,.80,vn(vec2(al*1.1,ac*3.)+7.))*(1.-smoothstep(.2,.6,lc))*step(1.6,hw);" +
    "   float ck=abs(vn(w.xz*.9+fb3(w.xz*.4)*1.8)-.5);c*=1.-.55*(1.-smoothstep(.004,.004+fa*.6,ck))*smoothstep(.45,.65,fb3(w.xz*.21+3.));" +
    "   float mh=length(vec2(mod(al+11.,37.)-18.5,ac-hw*.25));if(mh<.36){float rg=smoothstep(.30,.31,mh);c=mix(vec3(.13,.12,.11)*(.8+.35*step(.5,fract(mh*16.))),vec3(.05),rg);wet=.5;}" +
    "   vec2 dg=vec2(mod(al+5.,23.)-11.5,abs(ac)-(hw-.32));if(abs(dg.x)<.28&&abs(dg.y)<.16){c=vec3(.06)+vec3(.10)*step(.5,fract(dg.x*14.));wet=.4;}" +
    "  }else if(sf<1.5){vec3 st=stones(w.xz/.11+vec2(vn(w.xz*3.),vn(w.zx*3.))*.6);float j=st.x,kf=1.-smoothstep(.12,.5,fa/.11);" +   // granite setts, irregular
    "   c=vec3(.42,.41,.39)*(.72+.38*h1(st.yz+7.))*mix(vec3(1.),vec3(1.06,1.,.92),step(.7,h1(st.yz+2.)));c*=mix(1.,.35+.65*smoothstep(.04,.20,j),kf);c*=.88+.20*fbm(w.xz*.5);wet=.30+.55*sw;" +
    "   c*=mix(1.,.94+.10*smoothstep(.0,.45,j),kf);c=mix(c,vec3(.09,.10,.06),(1.-smoothstep(.02,.10,j))*kf*.30*smoothstep(.45,.7,fbm(w.xz*.8)));" +
    "   c*=1.-.10*(1.-smoothstep(0.,max(hw*.5,.8),abs(ac)));wet+=.10*(1.-smoothstep(0.,hw*.5+.5,abs(ac)));" +
    "  }else if(sf>3.5&&sf<4.5){vec2 sz=vec2(.20,.10);vec2 g=vec2(al,ac)/sz;g.x+=.5*step(.5,fract(g.y*.5));vec2 id=floor(g),f=fract(g);" +   // granite setts / paving blocks
    "   float j=min(min(f.x,1.-f.x),min(f.y,1.-f.y));float kf=1.-smoothstep(.15,.6,fa/sz.y);" +
    "   c=vec3(.54,.53,.51)*(.86+.20*h1(id+7.));c*=mix(1.,.62+.38*smoothstep(.03,.14,j),kf);c*=.85+.25*fbm(w.xz*.5);wet=.30+.55*sw;" +
    "   c=mix(c,vec3(.10,.12,.06),(1.-smoothstep(.02,.09,j))*kf*.35*smoothstep(.4,.7,fbm(w.xz*.8)));" +   // weeds and dirt in the joints
    "   c*=1.-.14*(1.-smoothstep(0.,max(hw*.5,.8),abs(ac)));wet+=.10*(1.-smoothstep(0.,hw*.5+.5,abs(ac)));c*=1.-.18*step(.992,h1(id+11.))*kf;" +   // polished walking line, an odd darker block
    "  }else if(sf<2.5){vec3 st=stones(w.xz/.07+vec2(vn(w.xz*5.),vn(w.zx*5.))*.5);vec2 id=st.yz;float j=st.x;float kf=1.-smoothstep(.10,.45,fa/.07);" +   // white limestone calcada, hand-laid
    "   c=vec3(.71,.69,.64)*(.84+.22*h1(id))*mix(vec3(1.),vec3(1.03,.99,.90),step(.82,h1(id+4.)));c*=mix(1.,.55+.45*smoothstep(.05,.22,j),kf);c*=mix(1.,.95+.08*smoothstep(0.,.5,j),kf);" +
    "   c*=.86+.20*fbm(w.xz*.4);c*=1.-.14*smoothstep(.55,.8,fb3(w.xz*.3+2.));" +
    "   float bd=step(hw-.32,abs(ac))*step(abs(ac),hw-.12)*step(.9,hw);c=mix(c,vec3(.12,.12,.12),bd*.85*kf);wet=.25+.5*sw;" +   // dark basalt border
    "   c*=1.-.16*(1.-smoothstep(0.,hw*.6+.4,abs(ac)));c*=1.-.22*step(.990,h1(id+5.))*kf;c=mix(c,vec3(.10,.10,.09),step(.9965,h1(floor(w.xz*9.)))*.7);" +   // grimy walking line, gaps, chewing-gum spots
    "  }else if(sf<3.5){c=vec3(.45,.38,.28)*(.72+.42*fbm(w.xz*.7));c*=.9+.15*vn(w.xz*6.);wet=.04+.35*sw;c*=1.-.25*smoothstep(.55,.7,fb3(w.xz*.4))*sw;" +   // earth / gravel, puddled when wet
    "  }else if(sf<5.5){float pl=fract(al/.18);c=vec3(.38,.28,.18)*(.8+.3*h1(vec2(floor(al/.18),0.)))*(1.-.5*(1.-smoothstep(0.,.08,min(pl,1.-pl))));wet=.15;" +   // timber
    "  }else{c=vec3(.70,.69,.66)*(.85+.2*fbm(w.xz*2.));wet=.2;}" +   // kerb stone
    // raindrops splashing on the street near the eye
    "  if(uRainNow>.01&&dE<45.){vec2 g=w.xz*3.,id=floor(g),f=fract(g)-.5;float ph=fract(uT*1.7+h1(id)*7.);float on=step(.55,h1(id+floor(uT*1.7+h1(id)*7.)*3.1));" +
    "   float rr=length(f-(h2(id)-.5)*.5);c+=vec3(.22)*on*(1.-ph)*(1.-smoothstep(.0,.035,abs(rr-ph*.32)))*uRainNow*(1.-smoothstep(20.,45.,dE));}" +
    "  c=mix(c,orc*1.05*(.85+.3*(c.r+c.g+c.b)),(sf<.5?.34:.18)*ok*smoothstep(35.,140.,dE));" +   // the real street surface, only far off (close up it brings in the cars and shadows of the photo)
    // a page layer (arrival, hazard, duration, likelihood) colours the street where it has a colour; transparent = normal street
    "  if(uHasLay>.5){vec4 lk=texture2D(uLay,vec2(w.x/uSpan.x+.5,w.z/uSpan.y+.5));c=mix(c,lin(lk.rgb)*(.78+.5*dot(c,vec3(.33))),.85*lk.a);}" +
     "}else if(mt<5.5){float hf=floor(tc.x/100.)/10.,W=mod(tc.x,100.),kd=floor(tc.y+.01),hs=tc.z,x=q.x,y=q.y;vec2 fw=vec2(fwidth(x),fwidth(y))*.6+.003;" +   // shopfront (realistic_shops.py)
    "  vec3 fr=hs<.2?vec3(.09,.20,.13):hs<.38?vec3(.30,.07,.06):hs<.52?vec3(.05,.05,.055):hs<.66?vec3(.34,.21,.11):hs<.82?vec3(.84,.83,.79):vec3(.52,.53,.55);if(kd>3.5&&kd<4.5)fr=vec3(.55,.56,.58);" +
    "  c=fr*(.82+.28*fb3(vec2(x*2.3,y*3.1)+hs*9.));c*=1.-.18*(1.-smoothstep(0.,.35,y));float rs=.50;" +
    "  if(fract(hs*13.)<.35&&y<rs-.04&&y>0.){vec2 g=vec2(x,y)/.14,id=floor(g),f=fract(g);float pat=step(.5,abs(f.x-.5)+abs(f.y-.5));c=mix(vec3(.80,.82,.84),vec3(.10,.22,.55),pat*.85)*(.85+.2*h1(id));c*=1.-.35*(1.-smoothstep(0.,.07,min(min(f.x,1.-f.x),min(f.y,1.-f.y))));}" +   // azulejo tiles under the window
    "  if(y<0.)c=vec3(.62,.60,.56)*(.8+.3*vn(vec2(x*4.,y)));" +   // stone step
    "  float dw=min(1.,W*.30),dx=fract(hs*7.)<.5?W-dw*.5-.25:W*.5,ty=hf-.42;" +
    "  float dr=bx(vec2(x,y),vec2(dx-dw*.5+.06,0.),vec2(dx+dw*.5-.06,ty-.06),fw);" +
    "  float wn=bx(vec2(x,y),vec2(.20,rs),vec2(W-.20,ty),fw)*(1.-bx(vec2(x,y),vec2(dx-dw*.5-.08,-1.),vec2(dx+dw*.5+.08,9.),fw));" +
    "  float nm=max(1.,floor((W-.4)/1.3)),cw=(W-.4)/nm,mx=(.5-abs(fract((x-.2)/cw)-.5))*cw,mul=1.-smoothstep(.03,.03+fw.x,mx);" +
    "  float op=max(wn*(1.-mul),dr);" +
    // what is seen inside, by the kind of business
    // a real room behind the glass: the view ray meets the floor, the ceiling, the side shelves or the back wall
    "  vec3 Tt=normalize(dpx*duy.y-dpy*dux.y+1e-6),Nn=normalize(N),vd=normalize(w-uEye);vec3 rd=vec3(dot(vd,Tt),vd.y,-dot(vd,Nn));rd.z=max(rd.z,.05);" +
    "  float Dp=3.0+1.6*hs,yc=ty+.55,tz=Dp/rd.z,tyv=rd.y>0.?(yc-y)/rd.y:-y/min(rd.y,-1e-4),txv=rd.x>0.?(W+.25-x)/rd.x:(x+.25)/max(-rd.x,1e-4);" +
    "  float tt=min(tz,min(tyv,txv));vec3 hp=vec3(x,y,0.)+rd*tt;float face=tt==tz?0.:tt==tyv?(rd.y>0.?1.:2.):3.;" +
    "  float hx=face<.5?hp.x:hp.z,hy=hp.y;" +
    "  vec3 inr=vec3(.05,.045,.04);float shelf=step(.82,fract(hy*2.6));vec2 ce=floor(vec2(hx*5.,hy*2.6));vec3 gd=mix(vec3(.6,.2,.15),vec3(.2,.4,.6),h1(ce+hs*37.))*(.4+.6*h1(ce+3.));" +
    "  if(kd<.5||(kd>5.5&&kd<6.5)){inr=mix(inr,gd,.6*step(.2,fract(hy*2.6)))+shelf*vec3(.35);}" +   // goods on shelves
    "  else if(kd<2.5){inr=hy<1.05?vec3(.16,.10,.06):vec3(.07,.05,.04);inr+=step(1.45,hy)*step(hy,1.85)*mix(vec3(.25,.12,.05),vec3(.10,.30,.12),h1(floor(vec2(hx*11.,0.))))*.8;}" +   // counter and bottles
    "  else if(kd<3.5){inr=vec3(.55,.58,.56)*(.6+.4*shelf)+gd*.25*(1.-shelf);}" +   // pharmacy: white shelves
    "  else if(kd<4.5){inr=vec3(.32,.33,.34)+vec3(.25,.05,.05)*bx(vec2(fract(hx*.5),hy),vec2(.3,1.1),vec2(.7,1.9),fw)*.8;}" +   // bank: bright, posters
    "  else if(kd<5.5){inr=vec3(.10,.09,.09)+mix(vec3(.6,.15,.2),vec3(.15,.3,.6),h1(floor(vec2(hx*2.5,0.))))*bx(vec2(fract(hx*2.5),hy),vec2(.25,.8),vec2(.75,1.9),fw)*.7;}" +   // clothes on mannequins
    "  else if(kd<7.5){inr=vec3(.30)*step(1.2,hy)*step(hy,1.9)+vec3(.05);}" +   // hairdresser: mirrors
    "  else{inr=vec3(.14,.10,.07);}" +
    "  if(face>1.5&&face<2.5){vec2 tl=floor(vec2(hp.x,hp.z)/.4);inr=vec3(.30,.28,.25)*(.75+.3*mod(tl.x+tl.y,2.));}" +   // tiled floor
    "  if(face>.5&&face<1.5){inr=vec3(.22)+vec3(1.,.96,.88)*.9*step(.6,fract(hp.z*.7))*step(abs(fract(hp.x*.5)-.5),.18);}" +   // ceiling lights
    "  inr*=(.95-.35*hp.z/Dp)*(.85+.4*smoothstep(yc-1.2,yc,hy));vec3 gc=inr;" +
    "  if(dr>0.)gc=mix(inr*.7,fr,1.-bx(vec2(x,y),vec2(dx-dw*.5+.16,.12),vec2(dx+dw*.5-.16,ty-.16),fw));" +   // door frame
    "  c=mix(c,gc*.55,op);glass=op*.72;em=inr*op*(.22+1.8*(1.-uDay));wet=.12;ao=1.;c=mix(c,fr*.8,mul*wn);" +
    " }else if(mt<6.5){float st=step(9.,q.y),v=q.y-st*10.,x=q.x;c=tc;" +   // awning: canvas, striped or plain, scalloped edge
    "  if(st>.5)c=mix(c,vec3(.86,.84,.78),step(.5,fract(x/.5)));" +
    "  if(v>1.){if(v>1.24-.07*(1.-abs(sin(x*PI/.3))))discard;}" +
    "  c*=.82+.22*fb3(vec2(x*1.4,v*2.5));c=mix(c,c*vec3(.92,.90,.82)+.03,.3);c*=1.-.25*smoothstep(.55,1.2,v)*vn(vec2(x*3.,1.));wet=.10;ao=.95;" +
    " }else if(mt<7.5){c=lin(sg.rgb)*1.15*(.92+.12*fb3(w.xz*2.+w.y*3.));wet=.18;em=c*(1.-uDay)*clamp(tc.x-.3,0.,3.)*.5;" +   // sign (signs.png)
    " }else if(mt<8.5){float zf=q.x,yy=q.y,sideF=1.-smoothstep(.5,.8,abs(n.y));c=tc;" +   // car paint: door seams, dark sills, road dust, clear coat
    "  c*=1.-.55*sideF*(1.-smoothstep(.006,.018,abs(zf-1.18)))*step(.32,yy)*step(yy,1.02);c*=1.-.45*sideF*(1.-smoothstep(.006,.018,abs(zf-2.30)))*step(.32,yy)*step(yy,1.0);" +
    "  c=mix(c,vec3(.05,.05,.055),(1.-smoothstep(.36,.40,yy))*.75);c=mix(c,c*.72+vec3(.07,.062,.05),(1.-smoothstep(.30,.80,yy))*.45);" +
    "  c*=.94+.08*vn(w.xz*3.+yy*7.);glass=.30;wet=.32;ao=.85+.15*smoothstep(.3,.8,yy);" +
    // the wheels show in their arches on the sides (the real ones sit inside the body); lamps and number plates at the ends
    "  float Lc=tf.y,Wc=tf.z,lx=tf.x;if(Lc>1.){float wz=zf<Lc*.5?zf-.80:zf-(Lc-.82);vec2 dw=vec2(wz,yy-.31);float rw=length(dw);" +
    "   if(abs(lx)>Wc*.5-.18&&rw<.37){glass=.04;wet=.12;ao=.8;if(rw>.315)c=vec3(.010);else if(rw>.205)c=vec3(.028)*(1.+.5*smoothstep(.27,.31,rw));" +
    "    else{float sp=step(.45,fract(atan(dw.y,dw.x)*.7958+.1));c=mix(vec3(.34,.35,.36),vec3(.05),(1.-sp)*step(.065,rw)*step(rw,.185));c=mix(c,vec3(.12),1.-smoothstep(.19,.205,rw));glass=.25;}}" +
    "   float end=max(1.-step(.12,zf),step(Lc-.12,zf)),lamp=step(abs(abs(lx)-Wc*.34),.16)*step(.64,yy)*step(yy,.76)*end;" +
    "   if(lamp>.5){if(zf<.5){c=vec3(.70,.70,.68);em=vec3(1.,.95,.85)*(1.-uDay)*.9;}else{c=vec3(.30,.015,.015);em=vec3(.7,.03,.01)*(1.-uDay)*.6;}glass=.65;}" +
    "   if(end>.5&&abs(lx)<.26&&yy>.40&&yy<.51){c=vec3(.80,.80,.76);glass=.05;}" +
    "   if(zf<.12&&abs(lx)<.42&&yy>.52&&yy<.62)c*=.25;}" +   // grille

    " }else if(mt<9.5){c=tc;glass=.55;ao=.8;" +   // car windows
    " }else{c=tc*.35;em=vec3(1.,.80,.50)*(.10+2.2*(1.-uDay));ao=1.;}" +   // lantern glass
    // anything standing in the river (bridge piers, the quay wall, pontoons, hulls): a dark wet band with green-brown
    // algae just above the water and a fainter tide stain above it, with a ragged top edge
    " if(uWL>-1e3&&mt<2.95&&glass<.01){float dz=w.y-uWL,vf=1.-smoothstep(.5,.8,abs(n.y));if(dz<2.6&&dz>-1.&&vf>0.){" +
    "  float e=vn(vec2(dot(w.xz,vec2(.8,.6))*1.3,w.y*.4)),a=(1.-smoothstep(.75+.35*e,1.25+.35*e,dz))*vf,t=(1.-smoothstep(1.7+.4*e,2.0+.5*e,dz))*vf;" +
    "  float st=vn(vec2(dot(w.xz,vec2(.6,-.8))*6.,w.y*1.5));" +   // streaks running down
    "  c=mix(c,c*vec3(.50,.48,.42)+vec3(.02,.022,.012),t*(.75+.25*st));" +
    "  c=mix(c,vec3(.040,.048,.026)*(.6+.8*vn(w.xz*3.+w.y*5.))*(.8+.4*st),a*.92);wet=max(wet,a*.30+t*.12);}}" +
    " float sh=shad(w,n)*cshad(w);" +
    " c*=lit(n,sh,ao,wrap);vec3 r=reflect(-v,n);float f=.03+.97*pow(1.-max(dot(n,v),0.),5.);vec3 sr=sky(vec3(r.x,abs(r.y),r.z));" +
    " c=mix(c,sr,clamp(f*wet*1.6,0.,.55));if(glass>0.)c=mix(c,sr*.85,glass*clamp(.16+f,0.,.9));" +
    " c+=sunC()*pow(max(dot(r,uSunL),0.),220.)*(wet*1.5+glass*2.)*sh*uSunK;c+=em;" +   // sun glints on wet stone and glass; lit shop windows, signs and lanterns
    " float eg=min(uSpan.x*.5-abs(w.x),uSpan.y*.5-abs(w.z)),ef=(1.-smoothstep(0.,550.,eg))*smoothstep(300.,1200.,dE);" +   // fade at the edge of the model, as the ground
    " vec3 hc=haze(c,w);hc=mix(hc,sky(normalize(vec3(-v.x,max(-v.y,.015),-v.z))),ef);gl_FragColor=vec4(outc(hc),1.);}";
  // reed clumps (material 3.7, tools/realistic_reeds.py): blades and seed heads cut out of two crossed quads;
  // q = (across, up) in 0..1, s = a seed per clump
  var REED = "float rdh(float n){return fract(sin(n*91.3458)*47453.5453);}" +
    "float reedA(vec2 q,float s){float x=q.x*19.+s*7.,i=floor(x),f=fract(x);float h=.55+.45*rdh(i+s*3.1);" +
    " float ln=(rdh(i*1.7+s)-.5)*.9*q.y*q.y,wd=.62*(1.-.75*q.y/h),d=abs(f-.5-ln);" +
    " float a=step(d,wd*.5)*step(q.y,h);float pl=step(h-.17,q.y)*step(q.y,h+.07)*step(d,.24)*step(.30,rdh(i*5.3+floor(q.y*46.)));return max(a,pl);}\n";
  var CITY_FS = "#extension GL_OES_standard_derivatives : enable\n" + FHEAD + HQ + COMMON + REED + CITY_FS_BODY;

  var BLD_VS = "attribute vec3 a_p,a_n,a_t; attribute vec2 a_q; attribute float a_m;" + TOWORLD +
    "varying vec3 w,N,tc,tf; varying vec2 q; varying float mt;" +
    "uniform float uT,uGust,uWL;" +
    // boats and the pontoon float on the water where they are: the level field of the two flood frames shown,
    // blended like the water surface, so they rise and fall with the forecast (Diogo, 27 Dec 2026)
    "uniform sampler2D uBLa,uBLb;uniform float uBL0,uBLs,uBMs,uBFr,uBHas;uniform vec2 uBGWH,uBSpan,uBWH;" +
    "float bdec(vec4 c){return uBL0+(c.r*65280.+c.g*255.)/65535.*uBLs;}" +
    "float boatL(vec2 xz){vec2 gp=((xz/uBSpan+.5)*uBWH-.5)/uBMs,g0=floor(gp),fr=gp-g0;float sa=0.,wa=0.,sb=0.,wb=0.;" +
    " for(int k=0;k<4;k++){vec2 o=vec2(float(k-2*(k/2)),float(k/2));vec2 gt=(g0+o+.5)/uBGWH;float wt=(o.x>.5?fr.x:1.-fr.x)*(o.y>.5?fr.y:1.-fr.y)+1e-4;" +
    "  vec4 a=texture2D(uBLa,gt),b=texture2D(uBLb,gt);if(a.a>.5){sa+=bdec(a)*wt;wa+=wt;}if(b.a>.5){sb+=bdec(b)*wt;wb+=wt;}}" +
    " return wa>0.&&wb>0.?mix(sa/wa,sb/wb,uBFr):wa>0.?sa/wa:wb>0.?sb/wb:-1e4;}" +
    "void main(){w=a_p;N=a_n;q=a_q;mt=a_m;tc=a_t;tf=a_t;" +
    " if(a_m>2.03&&a_m<2.07){float L=uBHas>.5?boatL(a_p.xz):-1e4;if(L<-1e3)L=uWL;" +
    "  if(L>1.)w.y+=clamp(L-10.5,-2.2,4.)+.03*sin(uT*.9+a_p.x*.2);}" +
    " if(a_m>3.6&&a_m<3.8){float g=1.+uGust*1.5;w.x+=.10*g*q.y*q.y*sin(uT*1.6+a_p.x*.45+a_p.z*.3);w.z+=.07*g*q.y*q.y*sin(uT*2.1+a_p.z*.5);}" +   // reeds sway
    " gl_Position=proj(w);}";

  // trees: one shared crown (leaf quads around a lumpy sphere) + trunk, instanced per tree (x, ground y, z, radius)
  var TREE_VS = "attribute vec3 a_o,a_c,a_n; attribute vec2 a_q; attribute float a_k,a_s; attribute vec4 a_i;" + TOWORLD +
    "uniform float uT,uGust,uSeason;varying vec3 w,N,tc,tf; varying vec2 q; varying float mt;" +
    "float hs(float x){return fract(sin(x)*43758.5453);}" +
    "void main(){float r=a_i.w,hg=r*.88+1.7,ang=hs(a_i.x*.137+a_i.z*.311)*6.2832,cs=cos(ang),sn=sin(ang);" +
    " mat2 R=mat2(cs,-sn,sn,cs);vec3 o=a_o,c=a_c,nn=a_n;o.xz=R*o.xz;c.xz=R*c.xz;nn.xz=R*nn.xz;" +
    " float hue=.85+.3*hs(a_i.x*.71+a_i.z*.23),sp=hs(a_i.x*.53+a_i.z*.97);" +
    // species: olive (low, wide, silvery), stone pine (flat umbrella crown on a tall trunk), the rest broadleaf
    " float olive=step(sp,.30)*step(r,4.5),pine=(1.-olive)*step(.30,sp)*step(sp,.46)*step(2.6,r);" +
    " vec3 sc=vec3(1.,mix(mix(.95,.72,olive),.40,pine),1.)*vec3(1.+.15*olive,1.,1.+.15*olive);hg=mix(mix(hg,r*.55+1.1,olive),r*.75+4.8,pine);" +
    " vec3 lc=mix(mix(vec3(.175*hue,.205,.110*hue),vec3(.205,.232,.150)*hue,olive),vec3(.10,.155,.075)*hue,pine);" +
    // winter: most broadleaf trees (plane trees along the river, poplars, ashes) are bare or brown from December to
    // February; olives, stone pines and the evergreen oaks stay green (uSeason: 0 summer .. 1 deep winter)
    " float dec=step(.62,sp)*(1.-olive)*(1.-pine),win=uSeason*dec*(.75+.25*hs(a_i.z*.71));" +
    " lc=mix(lc,vec3(.17,.115,.055)*hue,win*.85);" +
    " if(a_k<.5){w=a_i.xyz+vec3(0.,hg,0.)+o*r*sc+c*(.75+r/9.);mt=3.+.3*win;tc=lc*a_s*1.12;" +
    "  float g=1.+uGust*(1.5+sin(uT*.7+a_i.x*.01));" +   // stronger sway in rain and wind
    "  w.x+=.07*g*sin(uT*1.9+w.x*.35+w.z*.2)*(a_q.y+.3);w.z+=.05*g*sin(uT*2.3+w.z*.4)*(a_q.x+.3);}" +
    " else{float wd=(.13+.035*r)*(1.-.45*o.y)*mix(1.,1.7,olive)*mix(1.,.8,pine);vec3 tw=vec3(o.x*wd,-.5+o.y*(hg+.5),o.z*wd);" +
    "  tw.x+=olive*sin(o.y*5.+sp*20.)*.18*o.y;tw.z+=olive*cos(o.y*4.+sp*13.)*.15*o.y;" +   // twisted olive trunks
    "  w=a_i.xyz+tw;mt=2.;tc=mix(mix(vec3(.115,.095,.080),vec3(.20,.19,.17),olive),vec3(.30,.17,.10),pine);}" +
    " N=nn;q=a_q;tf=vec3(0.);gl_Position=proj(w);}";

  // moving traffic: one car mesh, instanced (position, heading, colour); local x = right, z = forward
  var CAR_VS = "attribute vec3 a_p,a_n; attribute vec2 a_q; attribute float a_m; attribute vec3 a_o,a_col; attribute vec2 a_h;" + TOWORLD +
    "varying vec3 w,N,tc,tf; varying vec2 q; varying float mt;uniform float uCarL,uCarW;" +
    "void main(){vec2 f=a_h,r=vec2(-f.y,f.x);w=vec3(a_o.x+r.x*a_p.x+f.x*a_p.z,a_o.y+a_p.y,a_o.z+r.y*a_p.x+f.y*a_p.z);" +
    " N=vec3(r.x*a_n.x+f.x*a_n.z,a_n.y,r.y*a_n.x+f.y*a_n.z);mt=a_m;tc=a_m<8.5&&a_m>7.5?a_col:a_m<9.5&&a_m>8.5?vec3(.03,.035,.04):a_m>9.5?vec3(1.,.95,.85):a_m>2.1&&a_m<2.3?vec3(.62,.63,.65):vec3(.035);" +
    " tf=vec3(a_p.x,uCarL,uCarW);q=a_q;gl_Position=proj(w);}";   // the body's size, for wheels and lamps drawn on it

  // people walking: one low figure, instanced; legs and arms swing about the hip and the shoulder
  var PEOPLE_VS = "attribute vec3 a_p,a_n; attribute float a_m; attribute vec3 a_o,a_col; attribute vec3 a_h;" + TOWORLD +
    "uniform float uT; varying vec3 w,N,tc,tf; varying vec2 q; varying float mt;" +
    "float hs(float x){return fract(sin(x)*43758.5453);}" +
    "void main(){vec2 f=a_h.xy,r=vec2(-f.y,f.x);float ph=uT*a_h.z*5.2+hs(a_o.x*.1+a_o.z*.37)*6.28;" +
    " vec3 p=a_p,n=a_n;float pv=a_m<.5?0.:a_m<2.5?.92:1.42,sg=(a_m>.5&&a_m<1.5)||(a_m>3.5)?1.:-1.,an=a_m>.5?sin(ph)*sg*(a_m<2.5?.45:.35):0.;" +
    " if(a_m>.5){float y=p.y-pv,z=p.z;p.y=pv+y*cos(an)-z*sin(an);p.z=y*sin(an)+z*cos(an);}" +
    " p.y+=a_m<.5?abs(sin(ph))*.03:0.;" +
    " w=vec3(a_o.x+r.x*p.x+f.x*p.z,a_o.y+p.y,a_o.z+r.y*p.x+f.y*p.z);N=vec3(r.x*n.x+f.x*n.z,n.y,r.y*n.x+f.y*n.z);" +
    " float k=hs(a_o.x*.71+a_o.z*.13);vec3 trou=k<.4?vec3(.06,.08,.16):k<.7?vec3(.10,.10,.11):vec3(.30,.28,.24);" +
    " vec3 skin=mix(vec3(.62,.45,.34),vec3(.36,.24,.17),step(.82,hs(a_o.z*.91)));" +
    " tc=a_m<.5?(p.y>1.48?skin:a_col):a_m<2.5?trou:(p.y<1.05?skin:a_col);" +
    " if(a_m<.5&&p.y>1.70)tc=vec3(.08,.06,.05)*(1.+2.*step(.85,k));" +   // hair
    " mt=2.;tf=vec3(0.);q=vec2(0.);gl_Position=proj(w);}";

  // soft contact shadow under each car (multiplied onto the ground)
  var DECAL_VS = "attribute vec2 a_c; attribute vec3 a_o; attribute vec2 a_h,a_s;" + TOWORLD +
    "varying vec2 dc;void main(){vec2 f=a_h,r=vec2(-f.y,f.x);vec2 e=vec2(a_s.y*.5+.35,a_s.x*.5+.35);" +
    " vec2 xz=a_o.xz+r*a_c.x*e.x+f*a_c.y*e.y;dc=a_c*e/vec2(a_s.y*.5,a_s.x*.5);gl_Position=proj(vec3(xz.x,a_o.y+.05,xz.y));}";
  var DECAL_FS = FHEAD + "varying vec2 dc;uniform float uK;void main(){float d=length(dc*vec2(1.,.92));" +
    " float k=1.-.62*uK*(1.-smoothstep(.70,1.25,d));gl_FragColor=vec4(vec3(k),1.);}";

  // grass near the eye (computers): tufts of blades on a grid that follows the camera, kept only where the picture
  // from above shows vegetation; height from the terrain; swaying; lit and shadowed like the rest
  var GRASS_VS = "attribute vec3 a_c; attribute vec2 a_g;" + TOWORLD +
    "uniform vec2 uC,uSpan,uWH; uniform float uSp,uR,uZmin,uZr,uT,uGust,uHasOr,uHasMask; uniform vec3 uEye; uniform vec4 uOrBox; uniform sampler2D uHm,uSat,uOr,uMask;" +
    "varying vec3 w; varying vec2 bq; varying vec3 gcol; varying float gk;" +
    "float h1(vec2 p){vec3 q=fract(vec3(p.xyx)*.1031);q+=dot(q,q.yzx+33.33);return fract((q.x+q.y)*q.z);}" +
    "float hz(vec2 t){vec4 h=texture2D(uHm,t);return uZmin+(h.r+h.g/256.)*uZr;}" +
    "void main(){vec2 cell=uC+a_g,j=vec2(h1(cell*.731),h1(cell*1.37+3.))-.5,p=cell+j*uSp*.95;" +
    " float d=length(p-uEye.xz),fade=1.-smoothstep(uR*.55,uR,d);" +
    " vec2 t=vec2(p.x/uSpan.x+.5,p.y/uSpan.y+.5),tp=t*uWH-.5,i=floor(tp),f=fract(tp);vec2 e=1./uWH;vec2 t0=(i+.5)*e;" +
    " float gz=mix(mix(hz(t0),hz(t0+vec2(e.x,0.)),f.x),mix(hz(t0+vec2(0.,e.y)),hz(t0+e),f.x),f.y);" +
    " vec3 col=texture2D(uSat,t).rgb;vec2 ou=(p-uOrBox.xy)/(uOrBox.zw-uOrBox.xy);" +
    " bool inb=ou.x>0.&&ou.y>0.&&ou.x<1.&&ou.y<1.;if(uHasOr>.5&&inb)col=texture2D(uOr,ou).rgb;" +
    " if(uHasMask<.5||!inb||texture2D(uMask,ou).r>.5){gl_Position=vec4(2.,2.,2.,1.);gk=0.;return;}" +   // only where roads and buildings are known, and off them
    " float g=clamp((col.g-max(col.r,col.b))/max(col.g,.05)*6.,0.,1.)*(1.-smoothstep(.55,.75,col.g)),k=fade*smoothstep(.06,.35,g);" +
    " if(k<.03){gl_Position=vec4(2.,2.,2.,1.);gk=0.;return;}" +
    " float an=h1(cell*2.1)*3.1416+a_c.z*1.5708;vec2 dr=vec2(cos(an),sin(an));float hg=(.22+.36*h1(cell*5.3))*(.5+.5*k);" +
    " vec3 pos=vec3(p.x+dr.x*a_c.x*.24,gz+a_c.y*hg,p.y+dr.y*a_c.x*.24);" +
    " pos.xz+=vec2(.05,.035)*a_c.y*a_c.y*sin(uT*1.7+p.x*.4+p.y*.3)*(1.+1.5*uGust);" +
    " w=pos;bq=vec2(a_c.x*.5+.5,a_c.y);gcol=col;gk=k;gl_Position=proj(pos);}";
  var GRASS_FS = FHEAD + HQ + COMMON + "varying vec3 w; varying vec2 bq; varying vec3 gcol; varying float gk;" +
    "void main(){if(w.y<uClip)discard;float bi=floor(bq.x*8.),fb=fract(bq.x*8.)-.5+(h1(vec2(bi,gk*17.))-.5)*.3*bq.y;" +
    " if(abs(fb)>.46*(1.-bq.y*.92))discard;" +
    " vec3 c=lin(gcol)*1.25*(.45+.75*bq.y)*(.80+.4*h1(vec2(bi,3.)));c=mix(c,c*vec3(1.15,1.05,.62),.35*step(.7,h1(vec2(bi,9.)))*bq.y);" +
    // the same patches of greener and drier grass as the ground under it (TER_FS), so the blades are not one even carpet
    " c*=.80+.45*fbm(w.xz*.09);c=mix(c,c*vec3(1.35,1.15,.55)+vec3(.025,.02,0.),smoothstep(.55,.78,fbm(w.xz*.035+3.1))*.55);" +
    " vec3 n=vec3(0.,1.,0.);float sh=shad(w,n)*cshad(w);c*=lit(n,sh,.6+.4*bq.y,1.);gl_FragColor=vec4(outc(haze(c,w)),1.);}";

  // sun shadow maps: depth packed into RGBA (any WebGL); leaves cut out as in the drawn crowns
  var SH_FS = FHEAD + "varying vec3 tc; varying vec2 q; varying float mt;" + REED +
    "float h1(vec2 p){vec3 q=fract(vec3(p.xyx)*.1031);q+=dot(q,q.yzx+33.33);return fract((q.x+q.y)*q.z);}" +
    "float vn(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(h1(i),h1(i+vec2(1,0)),f.x),mix(h1(i+vec2(0,1)),h1(i+vec2(1,1)),f.x),f.y);}" +
    "void main(){if(mt>2.9&&mt<3.5){vec2 u=q-.5;float an=atan(u.y,u.x),rr=length(u);float k=.34+.09*sin(an*4.+tc.x*90.)+.09*sin(an*11.+tc.y*160.);if(rr>k||vn(q*9.+tc.xy*190.)<.36+.52*clamp((mt-3.)/.3,0.,1.))discard;}" +
    " if(mt>3.6&&mt<3.8&&reedA(q,tc.x*31.+tc.z*17.)<.5)discard;" +
    " vec4 e=fract(gl_FragCoord.z*vec4(1.,255.,65025.,16581375.));e-=e.yzww*vec4(1./255.,1./255.,1./255.,0.);gl_FragColor=e;}";

  // water level field: one pass from the flood frame (steady water), then a few passes carrying the level outwards
  // into neighbours, but only on through ground lower than 0.5 m above that level (a dike crest stops it)
  var LV_VS = "attribute vec2 a_pos;void main(){gl_Position=vec4(a_pos,0.,1.);}";
  var LV_HEAD = FHEAD + "uniform sampler2D uV,uHm,uS;uniform vec2 uTx,uWH,uGTx;uniform float uMs,uHmax,uZr,uZmin,uL0,uLs;" +
    "float hz(vec2 t){vec4 h=texture2D(uHm,t);return uZmin+(h.r+h.g/256.)*uZr;}" +
    "vec4 enc(float L,float fl){float x=floor(clamp((L-uL0)/uLs,0.,1.)*65535.+.5);float hi=floor(x/256.);return vec4(hi/255.,(x-hi*256.)/255.,fl*60./255.,1.);}" +
    "float ldec(vec4 c){return uL0+(c.r*65280.+c.g*255.)/65535.*uLs;}" +
    "vec2 O(int i){return i==0?vec2(1,0):i==1?vec2(-1,0):i==2?vec2(0,1):i==3?vec2(0,-1):i==4?vec2(1,1):i==5?vec2(1,-1):i==6?vec2(-1,1):vec2(-1,-1);}";
  var LV_INIT = LV_HEAD +
    "void main(){vec2 ij=floor(gl_FragCoord.xy),cl=min(ij*uMs,uWH-1.),t=(cl+.5)*uTx;vec4 v=texture2D(uV,t),h=texture2D(uHm,t);" +
    " float d=v.b*uHmax;if(h.b<.5||v.a<.5||d<.05){gl_FragColor=vec4(0.);return;}" +
    " float L=uZmin+(h.r+h.g/256.)*uZr+d,rv=1e6;" +
    " for(int i=0;i<8;i++){vec2 tt=t+O(i)*uTx;vec4 nv=texture2D(uV,tt);float nd=nv.b*uHmax;if(nv.a>.5&&nd>=.5)rv=min(rv,hz(tt)+nd);}" +
    " if(rv<1e5&&L>rv+.10)L=rv;gl_FragColor=enc(L,2.);}";     // a bank cell held above the river beside it: the river level
  var LV_DIL = LV_HEAD +
    "void main(){vec2 ij=floor(gl_FragCoord.xy);vec4 s=texture2D(uS,(ij+.5)*uGTx);if(s.a>.5){gl_FragColor=s;return;}" +
    " vec2 cl=min(ij*uMs,uWH-1.),t=(cl+.5)*uTx;vec4 h=texture2D(uHm,t);if(h.b<.5){gl_FragColor=vec4(0.);return;}float z=uZmin+(h.r+h.g/256.)*uZr;" +
    " float best=1e6;for(int i=0;i<8;i++){vec4 nb=texture2D(uS,(ij+O(i)+.5)*uGTx);float fl=floor(nb.b*255./60.+.5);if(nb.a>.5&&fl<2.5)best=min(best,ldec(nb));}" +
    " if(best>1e5){gl_FragColor=vec4(0.);return;}gl_FragColor=enc(best,z<best+.5?1.:3.);}";   // 1: below or just above the level (mud the tide covers), carries on; 3: bank, stops

  // water: the forecast surface drawn at the level field; the shoreline is where that level meets the ground,
  // worked out for every pixel, so it follows the terrain smoothly instead of the model's 2 m cells
  var WATER_VS = "attribute vec3 a_position;attribute vec2 a_texcoord;uniform mat4 u_mvp;" +
    "uniform sampler2D u_velocity,u_velocity_next,u_heightmap,uLa,uLb;uniform float u_time_frac,u_h_max,u_z_range,u_ky,u_zmin,uMs;" +
    "uniform vec2 u_vel_range_x,u_vel_range_y,u_texel_size,uGWH;" + LVDEC +
    "varying vec2 v_uv;varying float v_depth;varying vec3 v_world_pos;varying vec2 v_flow;varying float v_keep;" +
    "void main(){v_uv=a_texcoord;vec2 tc=(a_texcoord/u_texel_size-a_texcoord+.5)*u_texel_size;" +
    // the level field holds one value per block of cells: blend the four blocks around the vertex (those that
    // carry a level), so the surface and the shoreline do not step from block to block (27 Dec 2026)
    " vec2 gp=floor(a_texcoord*(1./u_texel_size-1.)+.5)/uMs,g0=floor(gp),fr=gp-g0;float sa=0.,wa=0.,sb=0.,wb=0.;" +
    " for(int k=0;k<4;k++){vec2 o=vec2(float(k-2*(k/2)),float(k/2));vec2 gt=(g0+o+.5)/uGWH;float wt=(o.x>.5?fr.x:1.-fr.x)*(o.y>.5?fr.y:1.-fr.y)+1e-4;" +
    "  vec4 a=texture2D(uLa,gt),b=texture2D(uLb,gt);if(a.a>.5){sa+=ldec(a)*wt;wa+=wt;}if(b.a>.5){sb+=ldec(b)*wt;wb+=wt;}}" +
    " vec2 gq=floor(gp+.5),gc=(gq+.5)/uGWH;bool va=texture2D(uLa,gc).a>.5,vb=texture2D(uLb,gc).a>.5;" +   // where the water reaches: as before (nearest block)
    " float La=wa>0.?sa/wa:-1e4,Lb=wb>0.?sb/wb:-1e4;" +
    " vec4 hm=texture2D(u_heightmap,tc);float z=u_zmin+(hm.r+hm.g/256.)*u_z_range;" +
    " float L=va&&vb?mix(La,Lb,u_time_frac):va?mix(La,z-.05,u_time_frac):vb?mix(z-.05,Lb,u_time_frac):-1e4;" +
    " vec4 v0=texture2D(u_velocity,tc),v1=texture2D(u_velocity_next,tc),vt=mix(v0,v1,u_time_frac);" +
    " float wet=mix(step(.5,v0.a),step(.5,v1.a),u_time_frac);" +
    " v_flow=vec2(mix(u_vel_range_y.x,u_vel_range_y.y,vt.g),mix(u_vel_range_x.x,u_vel_range_x.y,vt.r))*wet;" +
    // a vertex just outside the water keeps the blended level of its neighbours (not 2 m under the ground), so the
    // triangles at the edge stay flat; the per-pixel shoreline then cuts them (before: pale sloping facets in steps)
    " float Ls=wa>0.&&wb>0.?mix(La,Lb,u_time_frac):wa>0.?La:wb>0.?Lb:-1e4;" +
    " vec3 p=a_position;v_keep=L>-1e3?1.:0.;p.y=(v_keep>.5?L+.02:Ls>-1e3?Ls+.02:z-2.)*u_ky-u_zmin*u_ky;" +
    " v_depth=L-z;v_world_pos=p;gl_Position=u_mvp*vec4(p,1.);}";
  var WATER_FS = FHEAD + HQ + COMMON +
    "varying vec2 v_uv; varying float v_depth; varying vec3 v_world_pos; varying vec2 v_flow; varying float v_keep;" +
    "uniform sampler2D uR,u_heightmap; uniform vec2 uRes,u_texel_size; uniform float uHasR,u_m2w,u_ky,u_zmin,uRain,u_z_range;" +
    "uniform vec3 uPier[16]; uniform float uNP; uniform vec2 uSpanW; uniform float uSpd,uSpdMax;" +
    "float hz(vec2 t){vec4 h=texture2D(u_heightmap,t);return u_zmin+(h.r+h.g/256.)*u_z_range;}" +
    "float hb(vec2 uv){vec2 p=uv*(1./u_texel_size-1.),i=floor(p),f=fract(p);vec2 t=(i+.5)*u_texel_size,dx=vec2(u_texel_size.x,0.),dy=vec2(0.,u_texel_size.y);" +
    " return mix(mix(hz(t),hz(t+dx),f.x),mix(hz(t+dy),hz(t+dx+dy),f.x),f.y);}" +
    "vec2 g2(vec2 p){float e=.35;return vec2(vn(p+vec2(e,0))-vn(p-vec2(e,0)),vn(p+vec2(0,e))-vn(p-vec2(0,e)));}" +
    "vec2 rings(vec2 p,float s,float o){vec2 r=vec2(0);p/=s;vec2 ip=floor(p);for(int j=-1;j<=1;j++)for(int i=-1;i<=1;i++){vec2 c=ip+vec2(float(i),float(j));" +
    " float ph=uT*(1.15+.5*h1(c+o))+h1(c*1.7+o)*9.;float k=floor(ph),t=ph-k;vec2 qq=c+h2(c+k*7.3+o);vec2 dl=p-qq;float dd=length(dl);float R=t*.95;" +
    " float a=(1.-t)*(1.-t)*smoothstep(0.,.08,t);r+=dl/(dd+1e-3)*sin((dd-R)*30.)*exp(-pow((dd-R)*11.,2.))*a;}return r;}" +
    "void main(){if(v_keep<.5)discard;" +
    " vec3 w=vec3(v_world_pos.x/u_m2w,v_world_pos.y/u_ky+u_zmin-.02,v_world_pos.z/u_m2w);float d=distance(w,uEye);vec3 v=normalize(uEye-w);" +
    " vec2 p=w.xz;float fd=1./(1.+d*.010);" +
    " float ht=hb(v_uv)+(fb3(p*.9)-.5)*.07*fd,dp=w.y-ht;if(dp<0.)discard;" +   // the ground is above the water here: the shore
    " vec2 fv=vec2(v_flow.x,-v_flow.y);float sp=length(fv);vec2 fl=sp>.02?fv/sp*min(sp*1.4,1.6):vec2(-.25,-.15);" +   // pattern drifts with the forecast flow
    " vec2 g=g2(p*.22-fl*uT*.16)*.055+g2(p*.75-fl*uT*.50+9.)*.050*fd+g2(p*2.6-fl*uT*1.1)*.038*fd*fd+g2(p*7.+vec2(uT*1.9,-uT*1.4))*.030*fd*fd*fd;" +
    " g*=mix(1.,.35,1.-smoothstep(0.,.25,dp));" +   // calmer in the shallows
    // gusts: wide patches of rougher and of glassy water drifting over the river, as seen from a height
    " float gu=smoothstep(.30,.72,fbm(p*.011+vec2(uT*.010,-uT*.006)+fbm(p*.004)*1.6));g*=mix(.70,1.45,gu);" +
    " float rk=(1.-smoothstep(25.,110.,d))*uRain;if(rk>0.)g+=rk*(rings(p,.75,0.)*.16+rings(p+3.3,.46,5.)*.11);" +
    " vec3 n=normalize(vec3(-g.x,1.,-g.y));float cs=max(dot(n,v),0.);float f=.05+.95*pow(1.-cs,3.4);f=min(f,.86);" +
    " vec3 rd=reflect(-v,n),r=sky(vec3(rd.x,abs(rd.y),rd.z))*.8;if(uHasR>0.){vec2 su=gl_FragCoord.xy/uRes;vec2 of=vec2(n.x,n.z)*vec2(.55,.9)*(.35+.65*fd);" +
    "  vec3 rm=texture2D(uR,clamp(su+vec2(of.x*.25,-abs(of.y)*.20-of.y*.15),.001,.999)).rgb;r=mix(r,pow(rm,vec3(2.2))*.92,uHasR);}" +   // the mirror fades out with height
    " float md=fbm(p*.035-fl*uT*.03)*.6+fbm(p*.22-fl*uT*.12)*.4;vec3 b=mix(vec3(.105,.079,.050),vec3(.165,.128,.083),smoothstep(.3,.7,md));" +
    " vec3 bc=mix(vec3(.068,.076,.054),vec3(.092,.097,.066),smoothstep(.3,.7,md));b=mix(bc,b,uTurb);b*=lit(vec3(0,1,0),cshad(w),1.,0.)*.86;" +   // estuary green-grey (webcam) .. flood brown (high river flow)
    " float tr=exp(-dp*mix(9.,24.,uTurb));float ed=smoothstep(0.,.035,dp);vec3 c=mix(b,r,f);" +
    " float sc=smoothstep(.62,.80,fbm(p*.9-fl*uT*.3+fbm(p*.3)*3.))*.10*fd*(.5+sp);c=mix(c,mix(vec3(.30,.33,.33),vec3(.42,.39,.33),uTurb),clamp(sc*(.4+.6*uTurb),0.,.3));" +
    // wakes behind the bridge piers that stand in the river (scene meta "piers"): a V of foam lines opening
    // downstream, churned water right behind the pier and a pressure wave at its nose; grows with the forecast current
    " float wk=0.;if(sp>.05&&uNP>.5){vec2 fdn=fv/sp,pq=vec2(-fdn.y,fdn.x);for(int i=0;i<16;i++){if(float(i)>=uNP)break;vec3 P=uPier[i];vec2 d=p-P.xy;" +
    "  float al=dot(d,fdn),ac=dot(d,pq);if(al>-P.z*2.&&al<42.){float sw=P.z+max(al,0.)*.22;" +
    "   float vv=exp(-pow((abs(ac)-sw)/(.30+al*.035),2.))*(1.-smoothstep(4.,42.,al))*step(0.,al)*(.6+.4*vn(vec2(al*.6-uT*sp*1.5,ac)));" +
    "   float tb=exp(-ac*ac/(P.z*P.z*1.5))*(1.-smoothstep(0.,26.,al))*step(-P.z*.5,al)*smoothstep(.35,.75,vn(p*1.4-fv*uT*.7));" +
    "   float bw=exp(-dot(d,d)/(P.z*P.z*2.4))*step(al,0.);wk+=vv*.9+tb+bw*.5;}}}" +
    " wk=clamp(wk*min(sp*1.4,1.),0.,1.);c=mix(c,mix(vec3(.36,.37,.36),vec3(.46,.43,.37),uTurb)*mix(.25,1.,uDay),wk*.55*fd);" +
    // a thin line of scum and foam along the shore, broken up and drifting
    " float sl=(1.-smoothstep(.0,.05+.05*vn(p*2.3+uT*.2),dp))*smoothstep(.35,.65,vn(p*1.6-fl*uT*.25));c=mix(c,mix(vec3(.34,.35,.33),vec3(.44,.40,.33),uTurb)*mix(.25,1.,uDay),sl*.45*fd);" +
    " vec3 hr=reflect(-v,n);c+=sunC()*pow(max(dot(hr,uSunL),0.),380.)*4.*uSunK*cshad(w)*fd;" +   // the sun glittering on the ripples
    // far away the ripples are too small to see: a broad, soft glitter path towards the sun, brighter on the gusty patches,
    // and the glassy patches show the sky more clearly
    " vec3 hf=reflect(-v,vec3(0,1,0));float gp=pow(max(dot(hf,uSunL),0.),mix(18.,60.,1.-gu));c+=sunC()*gp*(.25+.75*gu)*.55*uSunK*cshad(w)*(1.-fd);" +
    " c=mix(c,r,(1.-gu)*f*.35*(1.-fd));" +
    " float a=clamp(1.-tr*(1.-f),0.,1.)*ed;a=max(a,sl*.45*fd*ed);" +
    " float eg=min(min(v_uv.x,1.-v_uv.x)*uSpanW.x,min(v_uv.y,1.-v_uv.y)*uSpanW.y),ef=(1.-smoothstep(0.,550.,eg))*smoothstep(300.,1200.,d);" +
    // with "Corrente" on: the water coloured by the FLUXOS speed (viridis, 0 to uSpdMax m/s), as in forecast viewers
    " if(uSpd>.5){float sv=clamp(sp/uSpdMax,0.,1.);vec3 v0=vec3(.267,.005,.329),v1=vec3(.230,.322,.546),v2=vec3(.128,.567,.551),v3=vec3(.369,.789,.383),v4=vec3(.993,.906,.144);" +
    "  vec3 vc=sv<.25?mix(v0,v1,sv*4.):sv<.5?mix(v1,v2,sv*4.-1.):sv<.75?mix(v2,v3,sv*4.-2.):mix(v3,v4,sv*4.-3.);vc=pow(vc,vec3(2.2))*mix(.35,1.,uDay);" +
    "  c=mix(c,vc,.72);a=max(a,.85*ed);}" +
    " vec3 hc=haze(c,w);hc=mix(hc,sky(normalize(vec3(-v.x,max(-v.y,.015),-v.z))),ef);gl_FragColor=vec4(outc(hc),a);}";

  // Flow trails (Diogo, 27 Dec 2026: "curvy and dynamic, with trail"): particles carried by the FLUXOS velocity at the time
  // shown (blended between the two output frames, as the water), each drawing the path it has just followed as a fading,
  // tapering trail, coloured by the speed (one fixed scale, 0 to 1 m/s). Spawned around the point looked at, so the density
  // is the same at any zoom; the motion is sped up by a round factor shown in the legend (most of the estuary moves at a few
  // cm/s). Positions are 16-bit (6 cm over the 4 km grid), kept on the GPU in two RGBA8 textures (works on any WebGL).
  var VEC_SPEED_MAX = 1.0, FL_KMAX = 24;
  var FL_COMMON = FHEAD + "uniform sampler2D uV0,uV1;uniform float uFr,uHmax;uniform vec2 uRx,uRy,uSpanM;" +
    "vec2 dpos(vec4 e){return vec2(e.r*65280.+e.g*255.,e.b*65280.+e.a*255.)/65535.;}" +
    "vec4 epos(vec2 p){p=floor(clamp(p,0.,1.)*65535.+.5);vec2 hi=floor(p/256.);vec2 lo=p-hi*256.;return vec4(hi.x,lo.x,hi.y,lo.y)/255.;}" +
    "vec3 fv(vec2 uv){vec4 a=texture2D(uV0,uv),b=texture2D(uV1,uv);float wa=step(.5,a.a),wb=step(.5,b.a);" +
    " vec2 va=vec2(mix(uRy.x,uRy.y,a.g),mix(uRx.x,uRx.y,a.r))*wa,vb=vec2(mix(uRy.x,uRy.y,b.g),mix(uRx.x,uRx.y,b.r))*wb;" +
    " return vec3(mix(va,vb,uFr),mix(a.b*wa,b.b*wb,uFr)*uHmax);}" +       // x east, y north (m/s), z depth (m)
    "float rnd(vec2 c){return fract(sin(dot(c,vec2(12.9898,78.233)))*43758.5453);}" +
    // each particle lives 3 to 6 s (its own, from its slot), its age kept as 16 bits (0..1 of its life)
    "float dage(vec4 e){return (e.r*65280.+e.g*255.)/65535.;}float life(vec2 pu){return 3.+3.*rnd(pu*7.13+.37);}";
  var FL_QVS = "attribute vec2 a_pos;varying vec2 vu;void main(){vu=a_pos*.5+.5;gl_Position=vec4(a_pos,0.,1.);}";
  // one step of the particles: position (uMode 0) or age (uMode 1); both passes take the same reset decision
  var FL_STEP = FL_COMMON + "uniform sampler2D uP,uA;uniform float uDt,uSeed,uDrop,uMode,uAgeK;uniform vec2 uW0,uW1;varying vec2 vu;" +
    "void main(){vec2 p=dpos(texture2D(uP,vu));vec3 f=fv(p);float sp=length(f.xy);" +
    " float ag=dage(texture2D(uA,vu));bool r=ag>=.999||rnd(vu+uSeed)<uDrop||p.x<uW0.x||p.y<uW0.y||p.x>uW1.x||p.y>uW1.y||f.z<.05||sp<.01;" +
    " if(uMode<.5){vec2 q=r?mix(uW0,uW1,vec2(rnd(vu*1.37+uSeed+.11),rnd(vu*2.71+uSeed+.53))):p+vec2(f.x,-f.y)*uDt/uSpanM;gl_FragColor=epos(q);}" +
    " else{float a2=r?0.:min(1.,ag+uAgeK/life(vu));gl_FragColor=epos(vec2(a2,0.));}}";
  // the trail: the path back from the particle along the flow, uK points (each fragment: one point of one particle)
  var FL_TRAIL = FL_COMMON + "uniform sampler2D uP,uA;uniform float uH,uK1,uR;" +
    "void main(){vec2 ij=floor(gl_FragCoord.xy);float col=floor(ij.x/uK1),j=ij.x-col*uK1;vec2 pu=(vec2(col,ij.y)+.5)/uR;" +
    " vec2 p=dpos(texture2D(uP,pu));float h=uH*min(1.,dage(texture2D(uA,pu))*life(pu)/1.2);" +
    " for(int i=0;i<" + FL_KMAX + ";i++){if(float(i)>=j)break;vec3 f=fv(p);if(f.z<.02)break;p-=vec2(f.x,-f.y)*h/uSpanM;}" +
    " gl_FragColor=epos(p);}";
  // readout under the mouse: the two velocity frames at one point, read back as two pixels
  var FL_PROBE = FHEAD + "uniform sampler2D uV0,uV1;uniform vec2 uUv;void main(){gl_FragColor=gl_FragCoord.x<1.?texture2D(uV0,uUv):texture2D(uV1,uUv);}";
  var FL_VS = "attribute vec3 a_s;attribute vec2 a_id;" + TOWORLD +
    "uniform sampler2D uV0,uV1,uTr,uP,uA,uHm;uniform float uFr,uHmax,uZr,uK,uK1,uR,uPx,uVcap;uniform vec2 uRx,uRy,uSpanM,uRes;varying float vs,va,vh,vq;" +
    "float rnd(vec2 c){return fract(sin(dot(c,vec2(12.9898,78.233)))*43758.5453);}float dage(vec4 e){return (e.r*65280.+e.g*255.)/65535.;}float life(vec2 pu){return 3.+3.*rnd(pu*7.13+.37);}" +
    "vec2 dpos(vec4 e){return vec2(e.r*65280.+e.g*255.,e.b*65280.+e.a*255.)/65535.;}" +
    "vec3 fv(vec2 uv){vec4 a=texture2D(uV0,uv),b=texture2D(uV1,uv);float wa=step(.5,a.a),wb=step(.5,b.a);" +
    " vec2 va=vec2(mix(uRy.x,uRy.y,a.g),mix(uRx.x,uRx.y,a.r))*wa,vb=vec2(mix(uRy.x,uRy.y,b.g),mix(uRx.x,uRx.y,b.r))*wb;" +
    " return vec3(mix(va,vb,uFr),mix(a.b*wa,b.b*wb,uFr)*uHmax);}" +
    "vec2 tp(float j){return dpos(texture2D(uTr,(vec2(a_id.x*uK1+j,a_id.y)+.5)/vec2(uR*uK1,uR)));}" +
    "vec4 at(vec2 p){vec4 h=texture2D(uHm,p);float z=u_zmin+(h.r+h.g/256.)*uZr+fv(p).z+.08;vec2 m=(p-.5)*uSpanM;return proj(vec3(m.x,z,m.y));}" +
    "void main(){vs=0.;va=0.;vh=0.;vq=0.;gl_Position=vec4(9.,9.,9.,1.);vec2 pu=(a_id+.5)/uR,p0=dpos(texture2D(uP,pu));vec3 f=fv(p0);float sp=length(f.xy),lf=life(pu),as=dage(texture2D(uA,pu))*lf;" +
    " if(f.z<.05||sp<.01||as<=0.)return;" +
    " float j=a_s.x;vec4 A=at(tp(j)),B=at(tp(j+1.));if(A.w<=0.||B.w<=0.)return;" +
    " vec2 dd=(A.xy/A.w-B.xy/B.w)*uRes*.5;float sl=length(dd);if(sl<.15*uPx)return;" +     // from the older point B to the newer A
    " vec2 u=dd/sl,n=vec2(-u.y,u.x);float g=(j+1.-a_s.z)/uK;" +                    // 0 at the particle, 1 at the end of the trail
    " float w=mix(1.15,.35,g)*uPx;vec4 P=a_s.z>.5?A:B;P.xy+=n*a_s.y*w*2./uRes*P.w;vq=a_s.y;" +
    " P.xy+=u*(a_s.z>.5?.3:-.3)*uPx*2./uRes*P.w;" +                                  // overlap the segments a little (no gaps at bends)
    // fades in at birth and out at the end of its life, so particles do not pop in and out
    " gl_Position=P;vs=min(sp/uVcap,1.);va=.95*pow(1.-g,1.2)*smoothstep(0.,.5,as)*(1.-smoothstep(lf-.9,lf,as));vh=1.-g;}";
  var FL_FS = FHEAD + "varying float vs,va,vh,vq;" +
    // white streaks over the speed-coloured water (the colour is the speed; the streaks show where it goes)
    "void main(){vec3 c=vec3(1.);" +
    // a sharp core about one pixel wide with a faint glow either side (anti-aliased edges)
    " float q=abs(vq),k=max(1.-smoothstep(.22,.55,q),.32*(1.-q)*(1.-q));" +
    " c=mix(c,vec3(1.),.35*pow(vh,6.));gl_FragColor=vec4(c,va*k);}";       // the particle itself a touch brighter
  // rain: streaks around the eye (two boxes: near and far), as in the card
  var RAIN_VS = "attribute float a_k,a_i;" + TOWORLD +
    "uniform vec3 uE;uniform float uT0,uAsp,uSpanM;uniform vec3 uVel,uBox;varying float va,vs;" +
    "float h(float n){return fract(sin(n*12.9898)*43758.5453);}" +
    "void main(){float k=a_k,i=a_i;vec3 r=vec3(h(i+.13),h(i*1.37+3.1),h(i*1.91+7.7));float sp=.82+.36*h(i*2.3+1.);vec3 vel=uVel*vec3(1.,sp,1.);" +
    " vec3 p=r*uBox+vel*uT0;p=mod(p-uE+.5*uBox,uBox)-.5*uBox+uE;vec3 qq=p-vel*.055;vec4 A=proj(p),B=proj(qq);" +
    " float e=(k<.5||abs(k-1.)<.5||abs(k-3.)<.5)?0.:1.;float sd=(k<.5||abs(k-3.)<.5||abs(k-5.)<.5)?-1.:1.;" +
    " float Aw=A.w*uSpanM,Bw=B.w*uSpanM;if(Aw<.6||Bw<.6){gl_Position=vec4(9.,9.,9.,1.);va=0.;vs=0.;return;}" +
    " vec2 a0=A.xy/A.w,b0=B.xy/B.w;vec2 dr=normalize((b0-a0)*vec2(uAsp,1.)+1e-5);vec2 nn=vec2(-dr.y,dr.x)/vec2(uAsp,1.);vec4 X=e<.5?A:B;float D=X.w*uSpanM;" +
    " float wd=max(.0011/D*1.9,.00092);gl_Position=vec4((X.xy/X.w+nn*sd*wd)*X.w,X.z,X.w);vs=sd;" +
    " va=smoothstep(.6,2.4,D)*(1.-smoothstep(uBox.x*.30,uBox.x*.5,D))*min(1.,(.0011/D*1.9)/.00062*1.1+.25);va*=(e<.5?1.:.35);}";
  var RAIN_FS = FHEAD + "varying float va,vs;uniform float uA,uDay;void main(){gl_FragColor=vec4(vec3(.80,.84,.87)*mix(.15,1.,uDay),va*uA*(1.-vs*vs*.7));}";

  // film camera look (computers): the frame is drawn off screen, then bloom on the highlights, edge smoothing,
  // a film grade, vignette, a hint of lens colour fringing and fine moving grain
  var PP_VS = "attribute vec2 a_pos;varying vec2 uv;void main(){uv=a_pos*.5+.5;gl_Position=vec4(a_pos,0.,1.);}";
  var PP_BRIGHT = FHEAD + "varying vec2 uv;uniform sampler2D uS;uniform vec2 uPx;" +
    "void main(){vec3 c=vec3(0.);for(int i=0;i<4;i++){vec2 o=vec2(i==1||i==3?1.:-1.,i>1?1.:-1.)*uPx;vec3 s=texture2D(uS,uv+o).rgb;" +
    " float l=dot(s,vec3(.3,.59,.11));c+=s*smoothstep(.62,.95,l);}gl_FragColor=vec4(c*.25,1.);}";
  var PP_BLUR = FHEAD + "varying vec2 uv;uniform sampler2D uS;uniform vec2 uD;" +
    "void main(){vec3 c=texture2D(uS,uv).rgb*.227;c+=(texture2D(uS,uv+uD*1.385).rgb+texture2D(uS,uv-uD*1.385).rgb)*.316;" +
    " c+=(texture2D(uS,uv+uD*3.231).rgb+texture2D(uS,uv-uD*3.231).rgb)*.070;gl_FragColor=vec4(c,1.);}";
  // ambient occlusion from the depth of each pixel: corners, eaves and the foot of walls get less sky light
  var PP_AO = FHEAD + "varying vec2 uv;uniform sampler2D uS;uniform vec2 uPx;uniform float uN,uF,uFoc,uR;" +
    "float ld(vec2 p){float d=texture2D(uS,p).r*2.-1.;return 2.*uN*uF/(uF+uN-d*(uF-uN));}" +
    "void main(){float d0=texture2D(uS,uv).r;if(d0>.99999){gl_FragColor=vec4(1.);return;}float z=ld(uv);" +
    " float rp=clamp(uR*uFoc/z,3.,60.),ao=0.,ang=fract(sin(dot(uv,vec2(12.9898,78.233)))*43758.5453)*6.2832;" +
    " for(int i=0;i<12;i++){float f=(float(i)+.5)/12.;float a=ang+float(i)*2.4;vec2 o=vec2(cos(a),sin(a))*rp*f*uPx;" +
    "  float dz=z-ld(uv+o);ao+=smoothstep(uR*.02,uR*.25,dz)*(1.-smoothstep(uR*.8,uR*1.6,dz));}" +
    " gl_FragColor=vec4(vec3(1.-ao/12.),1.);}";
  var PP_COMP = FHEAD + "varying vec2 uv;uniform sampler2D uS,uB,uAO;uniform float uHasAO;uniform vec2 uPx;uniform float uT,uDay,uSunK,uStorm;" +
    "float lum(vec3 c){return dot(c,vec3(.3,.59,.11));}" +
    "float hh(vec2 p){vec3 q=fract(vec3(p.xyx)*.1031);q+=dot(q,q.yzx+33.33);return fract((q.x+q.y)*q.z);}" +
    "void main(){vec2 d=uv-.5;float r2=dot(d,d);" +
    // edge smoothing (FXAA-like: blend along the local edge)
    " vec3 cM=texture2D(uS,uv).rgb;float lM=lum(cM),lN=lum(texture2D(uS,uv+vec2(0.,uPx.y)).rgb),lS=lum(texture2D(uS,uv-vec2(0.,uPx.y)).rgb)," +
    "  lE=lum(texture2D(uS,uv+vec2(uPx.x,0.)).rgb),lW=lum(texture2D(uS,uv-vec2(uPx.x,0.)).rgb);" +
    " float mn=min(lM,min(min(lN,lS),min(lE,lW))),mx=max(lM,max(max(lN,lS),max(lE,lW)));vec3 c=cM;" +
    " if(mx-mn>max(.04,mx*.12)){vec2 dir=normalize(vec2(lS-lN,lE-lW)+1e-5)*uPx;c=(texture2D(uS,uv+dir*.5).rgb+texture2D(uS,uv-dir*.5).rgb+cM*2.)*.25;}" +
    // a little colour fringing towards the corners
    " vec2 ca=d*r2*.010;c.r=mix(c.r,texture2D(uS,uv+ca).r,.6);c.b=mix(c.b,texture2D(uS,uv-ca).b,.6);" +
    " if(uHasAO>.5){float ao=(texture2D(uAO,uv).r*2.+texture2D(uAO,uv+uPx*vec2(2.,1.)).r+texture2D(uAO,uv-uPx*vec2(1.,2.)).r)*.25;c*=mix(1.,ao,.55);}" +
    " c+=texture2D(uB,uv).rgb*mix(.28,.45,1.-uDay);" +   // bloom
    // film grade: gentle S-curve, cool shadows and warm highlights in sun, a touch richer colour
    " c=mix(c,c*c*(3.-2.*c),.22);float l=lum(c);c=mix(c,c*vec3(.94,1.,1.07),(1.-smoothstep(.0,.45,l))*.35);" +
    " c=mix(c,c*vec3(1.05,1.,.92),smoothstep(.45,1.,l)*.45*uSunK);c=mix(vec3(l),c,1.06-.12*uStorm);" +
    " c*=1.-.30*pow(r2*2.,1.15);" +   // vignette
    " c+=(hh(uv*vec2(1733.,977.)+fract(uT*7.)*91.)-.5)*.030*(1.-l*.6);" +   // grain
    " gl_FragColor=vec4(clamp(c,0.,1.),1.);}";

  // ------------------------------------------------------------------ helpers
  function compile(gl, vs, fs) {
    var p = gl.createProgram();
    [[gl.VERTEX_SHADER, vs], [gl.FRAGMENT_SHADER, fs]].forEach(function (x) {
      var s = gl.createShader(x[0]); gl.shaderSource(s, x[1]); gl.compileShader(s);
      if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error("realistic shader: " + gl.getShaderInfoLog(s));
      gl.attachShader(p, s);
    });
    gl.linkProgram(p);
    if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error("realistic link: " + gl.getProgramInfoLog(p));
    var U = {}, A = {};
    p.u = function (n) { return n in U ? U[n] : (U[n] = gl.getUniformLocation(p, n)); };
    p.a = function (n) { return n in A ? A[n] : (A[n] = gl.getAttribLocation(p, n)); };
    return p;
  }
  async function fetchGz(url) {
    var r = await fetch(url, { cache: "force-cache" });
    if (!r.ok) throw new Error(url + ": " + r.status);
    if (typeof DecompressionStream === "undefined") throw new Error("no DecompressionStream");
    var s = r.body.pipeThrough(new DecompressionStream("gzip"));
    return new Float32Array(await new Response(s).arrayBuffer());
  }
  function rng(seed) { return function () { seed = (seed * 1664525 + 1013904223) >>> 0; return seed / 4294967296; }; }
  function gauss(R) { var u = 1 - R(), v = R(); return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * v); }

  // one crown: n leaf quads of size sz (m); returns Float32Array, 13 floats per vertex
  function crown(n, sz, seed) {
    var R = rng(seed), out = [], i, k;
    for (i = 0; i < n; i++) {
      var d = [gauss(R), gauss(R), gauss(R)], l = Math.hypot(d[0], d[1], d[2]) || 1;
      d = [d[0] / l, Math.abs(d[1] / l) * 1.25 - .42, d[2] / l];
      var rad = (.50 + .55 * Math.pow(R(), .6)) * (1 + .24 * Math.sin(d[0] * 6 + seed) * Math.cos(d[2] * 5) + .14 * Math.sin(d[1] * 9));
      var o = [d[0] * rad, d[1] * rad, d[2] * rad];
      var a = [gauss(R), gauss(R), gauss(R)]; l = Math.hypot(a[0], a[1], a[2]) || 1; a = [a[0] / l, a[1] / l, a[2] / l];
      var t = [d[0] + gauss(R) * .5, d[1] + gauss(R) * .5, d[2] + gauss(R) * .5];
      var b = [a[1] * t[2] - a[2] * t[1], a[2] * t[0] - a[0] * t[2], a[0] * t[1] - a[1] * t[0]]; l = Math.hypot(b[0], b[1], b[2]) || 1; b = [b[0] / l, b[1] / l, b[2] / l];
      var s = sz * (.7 + .6 * R());
      var nr = [d[0], d[1] + .35, d[2]]; l = Math.hypot(nr[0], nr[1], nr[2]) || 1; nr = [nr[0] / l, nr[1] / l, nr[2] / l];
      var shade = (.55 + .45 * Math.min(1, Math.max(0, (d[1] + .25) / 1.2))) * (.85 + .3 * R());
      var C = [[-1, -1], [1, -1], [1, 1], [-1, -1], [1, 1], [-1, 1]], UV = [[0, 0], [1, 0], [1, 1], [0, 0], [1, 1], [0, 1]];
      for (k = 0; k < 6; k++) {
        var cx = C[k][0] * s, cy = C[k][1] * s;
        out.push(o[0], o[1], o[2], a[0] * cx + b[0] * cy, a[1] * cx + b[1] * cy, a[2] * cx + b[2] * cy,
          nr[0], nr[1], nr[2], UV[k][0], UV[k][1], 0, shade);
      }
    }
    for (i = 0; i < 6; i++) {    // trunk: 6 sides, tapering
      var t0 = i * Math.PI / 3, t1 = (i + 1) * Math.PI / 3, P = [[t0, 0], [t1, 0], [t1, 1], [t0, 0], [t1, 1], [t0, 1]];
      for (k = 0; k < 6; k++) out.push(Math.cos(P[k][0]), P[k][1], Math.sin(P[k][0]), 0, 0, 0, Math.cos(t0), 0, Math.sin(t0), 0, 0, 1, 1);
    }
    return new Float32Array(out);
  }

  // the scene is drawn in metres from the grid centre: only usable on the grid it was built for
  function sameGrid(g, m) {
    if (!g || !m) return false;
    if (g.width !== m.width || g.height !== m.height || Math.abs(g.cellsize - m.cellsize) > 1e-6) return false;
    var a = g.bbox || {}, b = m.bbox || {};
    return ["sw_lat", "sw_lon", "ne_lat", "ne_lon"].every(function (k) { return Math.abs((a[k] || 0) - (b[k] || 0)) < 1e-5; });
  }

  // ------------------------------------------------------------------ the layer
  function Realistic(viewer) {
    this.v = viewer; this.on = false; this.ready = false; this.loading = false;
    this.quality = MOBILE ? 0 : 2;     // 2 full, 1 no mirror, 0 phone
    this.level = null; this._lvT = 0; this._lvKey = "";
    this._fps = []; this._lastT = 0;
    this._step = 0;                    // place on the speed ladder (below)
    var self = this;
    window.addEventListener("resize", function () { self._applyRes(); });
  }
  // speed ladder, cheapest last: [most pixels per CSS pixel, quality]. The realistic shaders cost per pixel, so on a
  // 2x or 3x screen fewer pixels come first (the film pass smooths the edges); then the mirror, then shadows / film / grass
  var LADDER = MOBILE ? [[2, 0], [1.5, 0], [1.1, 0]] : [[3, 2], [1.5, 2], [1.5, 1], [1.2, 1], [1, 0]];
  Realistic.prototype._applyStep = function () {
    var L = LADDER[this._step]; this.quality = L[1]; this._cullKey = ""; this._applyRes();
  };
  Realistic.prototype._applyRes = function () {
    var c = this.v.gl.canvas, dpr = window.devicePixelRatio || 1;
    var pr = this.on ? Math.max(1, Math.min(dpr, LADDER[this._step][0])) : dpr;
    var w = Math.round(window.innerWidth * pr), h = Math.round(window.innerHeight * pr);
    if (c.width !== w || c.height !== h) {
      c.width = w; c.height = h;
      if (this.v.rebuildPostFBOs) try { this.v.rebuildPostFBOs(); } catch (e) {}
    }
  };
  Realistic.prototype.toggle = async function () {
    if (this.on) { this.setOn(false); return; }
    if (!this.ready) {
      if (this.loading) return;
      this.loading = true; this.ui();
      try { await this.load(); this.ready = true; }
      catch (e) { console.warn("realistic view:", e); this.loading = false; this.toast(txt("Não foi possível abrir a vista realista neste navegador.", "The realistic view could not be opened in this browser.", "No se pudo abrir la vista realista en este navegador.")); this.ui(); return; }
      this.loading = false;
    }
    this.setOn(true);
  };
  Realistic.prototype.setOn = function (on) {
    var v = this.v;
    if (on && !this.on) {
      this._exag = v.camera.ground ? null : v.exaggeration;
      this.trueScale();
      this._fps = []; this._t0 = performance.now(); this._lastT = 0; this._strikes = 0;
    } else if (!on && this.on) {
      if (this._exag && !v.camera.ground && Math.abs(this._exag - v.exaggeration) > 1e-9) {
        v.exaggeration = this._exag; this._syncExag(); v.rebuildTerrainMesh();
      }
    }
    this.on = on; this._applyRes(); this.ui();
  };
  Realistic.prototype._syncExag = function () {
    var v = this.v, sl = document.getElementById("sl-exag"), vl = document.getElementById("v-exag");
    if (sl) sl.value = Math.max(+sl.min || 0, Math.round(v.exaggeration * 1000));
    if (vl) vl.textContent = v.exaggeration.toFixed(3) + "x";
  };
  Realistic.prototype.trueScale = function () {
    var v = this.v, m = v.meta, t = (m.z_max - m.z_min) / (m.height * m.cellsize);
    if (Math.abs(v.exaggeration - t) > 1e-9) { v.exaggeration = t; this._syncExag(); v.rebuildTerrainMesh(); }
  };

  Realistic.prototype.load = async function () {
    var gl = this.v.gl;
    this.inst = gl.getExtension("ANGLE_instanced_arrays");
    this.deriv = gl.getExtension("OES_standard_derivatives");
    if (!this.inst || !this.deriv) throw new Error("WebGL extensions missing");
    var meta = await (await fetch(this.base + "meta.json", { cache: "no-cache" })).json();
    if (!sameGrid(meta.grid, this.v.meta)) throw new Error("scene built for another grid");
    var ver = "?v=" + encodeURIComponent(meta.built || "");   // a rebuilt scene is fetched again
    var both = await Promise.all([fetchGz(this.base + "buildings.bin.gz" + ver), fetchGz(this.base + "trees.bin.gz" + ver)]);
    this.meta = meta;
    if (meta.signs) {                                // shop signs with their real names (realistic_shops.py); loaded on
      var im = new Image(), self0 = this;            // the side: an image that never finishes must not hold up the view
      im.onload = function () {
        try {
          var t = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, t);
          gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, im); gl.generateMipmap(gl.TEXTURE_2D);
          gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
          [gl.TEXTURE_WRAP_S, gl.TEXTURE_WRAP_T].forEach(function (k) { gl.texParameteri(gl.TEXTURE_2D, k, gl.CLAMP_TO_EDGE); });
          self0.signTex = t;
        } catch (e) { self0.signTex = null; }
      };
      im.src = this.base + "signs.png" + ver;
    }
    if (meta.ortho) {                                // the town from above (realistic_ortho.py), loaded on the side
      var oim = new Image(), self1 = this, big = !MOBILE && gl.getParameter(gl.MAX_TEXTURE_SIZE) >= 8192;
      oim.onload = function () {
        try {
          var t = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, t);
          gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGB, gl.RGB, gl.UNSIGNED_BYTE, oim); gl.generateMipmap(gl.TEXTURE_2D);
          gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
          [gl.TEXTURE_WRAP_S, gl.TEXTURE_WRAP_T].forEach(function (k) { gl.texParameteri(gl.TEXTURE_2D, k, gl.CLAMP_TO_EDGE); });
          var af = gl.getExtension("EXT_texture_filter_anisotropic");
          if (af) gl.texParameterf(gl.TEXTURE_2D, af.TEXTURE_MAX_ANISOTROPY_EXT, Math.min(8, gl.getParameter(af.MAX_TEXTURE_MAX_ANISOTROPY_EXT)));
          self1.orTex = t;
        } catch (e) { self1.orTex = null; }
      };
      oim.src = this.base + (big ? "ortho.jpg" : "ortho_s.jpg") + ver;
      if (!MOBILE && meta.ortho.mask) {              // no grass on roads and inside buildings
        var mim = new Image();
        mim.onload = function () {
          var t = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, t);
          gl.texImage2D(gl.TEXTURE_2D, 0, gl.LUMINANCE, gl.LUMINANCE, gl.UNSIGNED_BYTE, mim);
          [gl.TEXTURE_MIN_FILTER, gl.TEXTURE_MAG_FILTER].forEach(function (k) { gl.texParameteri(gl.TEXTURE_2D, k, gl.LINEAR); });
          [gl.TEXTURE_WRAP_S, gl.TEXTURE_WRAP_T].forEach(function (k) { gl.texParameteri(gl.TEXTURE_2D, k, gl.CLAMP_TO_EDGE); });
          self1.maskTex = t;
        };
        mim.src = this.base + meta.ortho.mask + ver;
      }
    }
    var B = both[0], T = both[1];
    this.nB = B.length / 12; this.tiles = meta.tiles || [[0, 0, 0, this.nB]]; this.dtiles = meta.detail_tiles || [];
    this.bBuf = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, this.bBuf); gl.bufferData(gl.ARRAY_BUFFER, B, gl.STATIC_DRAW);
    this.trees = T; this.nT = T.length / 4;
    this.lods = (MOBILE ? [[260, .36, 30], [90, .62, 110], [24, 1.2, 380], [8, 2.2, 900]]
                        : [[1000, .22, 45], [260, .42, 170], [60, .95, 520], [14, 2.0, 2200]]).map(function (L, i) {
      var mesh = crown(L[0], L[1], 11 + i), b = gl.createBuffer();
      gl.bindBuffer(gl.ARRAY_BUFFER, b); gl.bufferData(gl.ARRAY_BUFFER, mesh, gl.STATIC_DRAW);
      return { buf: b, n: mesh.length / 13, dist: L[2], ibuf: gl.createBuffer(), count: 0 };
    });
    var nR = 22000, k6 = new Float32Array(6), ii = new Float32Array(nR);
    for (var i = 0; i < 6; i++) k6[i] = i;
    for (i = 0; i < nR; i++) ii[i] = i;
    this.rK = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, this.rK); gl.bufferData(gl.ARRAY_BUFFER, k6, gl.STATIC_DRAW);
    this.rI = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, this.rI); gl.bufferData(gl.ARRAY_BUFFER, ii, gl.STATIC_DRAW);
    this.P = {
      sky: compile(gl, SKY_VS, SKY_FS), ter: compile(gl, TER_VS, TER_FS), bld: compile(gl, BLD_VS, CITY_FS),
      tree: compile(gl, TREE_VS, CITY_FS), water: compile(gl, WATER_VS, WATER_FS), rain: compile(gl, RAIN_VS, RAIN_FS),
      lvInit: compile(gl, LV_VS, LV_INIT), lvDil: compile(gl, LV_VS, LV_DIL),
    };
    if (!MOBILE) { this.P.ppB = compile(gl, PP_VS, PP_BRIGHT); this.P.ppBl = compile(gl, PP_VS, PP_BLUR); this.P.ppC = compile(gl, PP_VS, PP_COMP); this.P.ppAO = compile(gl, PP_VS, PP_AO); this.depthTexExt = gl.getExtension("WEBGL_depth_texture"); }
    if (!MOBILE) {
      this.P.shBld = compile(gl, BLD_VS, SH_FS); this.P.shTree = compile(gl, TREE_VS, SH_FS); this.P.shCar = compile(gl, CAR_VS, SH_FS);
      this.P.grass = compile(gl, GRASS_VS, GRASS_FS);
      var gc = [], gi = [], R = 30, SP = .34;                 // one tuft: two crossed quads; instances on a 60 m grid
      [0, 1].forEach(function (qd) { [[-1, 0], [1, 0], [1, 1], [-1, 0], [1, 1], [-1, 1]].forEach(function (c) { gc.push(c[0], c[1], qd); }); });
      for (var gy = -R; gy <= R; gy += SP) for (var gx = -R; gx <= R; gx += SP) if (gx * gx + gy * gy <= R * R) gi.push(gx, gy);
      this.grass = { R: R, SP: SP, n: gi.length / 2, cb: gl.createBuffer(), ib: gl.createBuffer() };
      gl.bindBuffer(gl.ARRAY_BUFFER, this.grass.cb); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(gc), gl.STATIC_DRAW);
      gl.bindBuffer(gl.ARRAY_BUFFER, this.grass.ib); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(gi), gl.STATIC_DRAW);
    }
    this.lvCache = [];                               // [{src: flood frame texture, tex: its level field}]
    this.P.car = compile(gl, CAR_VS, CITY_FS);
    this.P.people = compile(gl, PEOPLE_VS, CITY_FS);
    this.P.decal = compile(gl, DECAL_VS, DECAL_FS);
    this.decalQuad = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, this.decalQuad);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, 1, 1, -1, -1, 1, 1, -1, 1]), gl.STATIC_DRAW);
    this.decalDyn = gl.createBuffer();
    var selfC = this;
    fetch(this.base + "car.json" + ver).then(function (r) { return r.json(); }).then(function (j) {
      // four car bodies (same as the scene builder's); the hatchback also drives the moving traffic
      selfC.carKinds = j.kinds.map(function (k) {
        var m = j.meshes[k], b = gl.createBuffer();
        gl.bindBuffer(gl.ARRAY_BUFFER, b); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(m.v), gl.STATIC_DRAW);
        return { buf: b, n: m.v.length / 9, L: m.L, W: m.W, ibuf: gl.createBuffer(), count: 0 };
      });
      var h = selfC.carKinds[0];
      gl.bindBuffer(gl.ARRAY_BUFFER, selfC.carMesh.buf); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(j.meshes[j.kinds[0]].v), gl.STATIC_DRAW);
      selfC.carMesh.n = h.n;
      selfC.parked = new Float32Array(j.parked);   // x, y, z, heading x, heading z, kind, r, g, b
      var n = selfC.parked.length / 9, out = new Float32Array(n * 7);
      for (var i = 0; i < n; i++) {
        var P = selfC.parked, kd = selfC.carKinds[P[9 * i + 5]];
        out.set([P[9 * i], P[9 * i + 1], P[9 * i + 2], P[9 * i + 3], P[9 * i + 4], kd.L, kd.W], 7 * i);
      }
      selfC.decalStatic = { buf: gl.createBuffer(), n: n }; gl.bindBuffer(gl.ARRAY_BUFFER, selfC.decalStatic.buf); gl.bufferData(gl.ARRAY_BUFFER, out, gl.STATIC_DRAW);
      selfC._cullKey = "";
    }).catch(function () {});
    (function (self) {                               // a person 1.75 m: legs (1, 2), body and head (0), arms (3, 4)
      var V = [];
      function box(cx, cz, hx, hz, y0, y1, m) {
        var x0 = cx - hx, x1 = cx + hx, z0 = cz - hz, z1 = cz + hz;
        function q(a, b, c, d, n) { [a, b, c, a, c, d].forEach(function (p) { V.push(p[0], p[1], p[2], n[0], n[1], n[2], m); }); }
        q([x1, y0, z0], [x1, y0, z1], [x1, y1, z1], [x1, y1, z0], [1, 0, 0]); q([x0, y0, z1], [x0, y0, z0], [x0, y1, z0], [x0, y1, z1], [-1, 0, 0]);
        q([x0, y0, z1], [x0, y1, z1], [x1, y1, z1], [x1, y0, z1], [0, 0, 1]); q([x1, y0, z0], [x1, y1, z0], [x0, y1, z0], [x0, y0, z0], [0, 0, -1]);
        q([x0, y1, z0], [x1, y1, z0], [x1, y1, z1], [x0, y1, z1], [0, 1, 0]);
      }
      box(-.09, 0, .07, .09, 0, .92, 1); box(.09, 0, .07, .09, 0, .92, 2);
      box(0, 0, .19, .11, .90, 1.46, 0); box(0, 0, .06, .07, 1.46, 1.52, 0); box(0, .01, .10, .11, 1.52, 1.76, 0);
      box(-.25, 0, .05, .06, .82, 1.44, 3); box(.25, 0, .05, .06, .82, 1.44, 4);
      self.personMesh = { buf: gl.createBuffer(), n: V.length / 7, ibuf: gl.createBuffer() };
      gl.bindBuffer(gl.ARRAY_BUFFER, self.personMesh.buf); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(V), gl.STATIC_DRAW);
    })(this);
    (function (self) {                               // the car mesh: body, cabin (glass sides, painted roof), wheels, lamps
      var V = [];
      function quad(a, b, c, d, n, m) { [a, b, c, a, c, d].forEach(function (p) { V.push(p[0], p[1], p[2], n[0], n[1], n[2], 0, 0, m); }); }
      function box(cx, cz, hx, hz, y0, y1, m, opt) {
        opt = opt || {};
        var x0 = cx - hx, x1 = cx + hx, z0 = cz - hz, z1 = cz + hz, ms = opt.side == null ? m : opt.side;
        quad([x1, y0, z0], [x1, y0, z1], [x1, y1, z1], [x1, y1, z0], [1, 0, 0], ms);
        quad([x0, y0, z1], [x0, y0, z0], [x0, y1, z0], [x0, y1, z1], [-1, 0, 0], ms);
        quad([x0, y0, z1], [x0, y1, z1], [x1, y1, z1], [x1, y0, z1], [0, 0, 1], opt.front == null ? m : opt.front);
        quad([x1, y0, z0], [x1, y1, z0], [x0, y1, z0], [x0, y0, z0], [0, 0, -1], opt.back == null ? m : opt.back);
        if (opt.top !== false) quad([x0, y1, z0], [x1, y1, z0], [x1, y1, z1], [x0, y1, z1], [0, 1, 0], m);
      }
      // body lofted from a hatchback side profile (front at +z): (z from the front, belt line, roof line)
      var PR = [[0, .62, .62], [.15, .82, .82], [.95, .98, .98], [1.75, 1.02, 1.46], [3.35, 1.04, 1.46], [3.85, 1.02, 1.18], [4.0, .92, .92]];
      var Wd = 1.72, y0 = .28, rings = PR.map(function (pr) {
        var z = 2.0 - pr[0], w2 = Wd / 2, t2 = pr[2] > pr[1] + .05 ? w2 * .80 : w2;
        return [[-w2, y0, z], [w2, y0, z], [w2, pr[1], z], [t2, pr[2], z], [-t2, pr[2], z], [-w2, pr[1], z]];
      });
      function nrm(a, b, c) {
        var u = [b[0] - a[0], b[1] - a[1], b[2] - a[2]], v = [c[0] - a[0], c[1] - a[1], c[2] - a[2]];
        var n = [u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]], l = Math.hypot(n[0], n[1], n[2]) || 1;
        return [n[0] / l, n[1] / l, n[2] / l];
      }
      for (var k = 0; k < rings.length - 1; k++) {
        var A = rings[k], Bq = rings[k + 1], cab = PR[k][2] > PR[k][1] + .05 || PR[k + 1][2] > PR[k + 1][1] + .05;
        for (var e = 0; e < 6; e++) {
          var q4 = [A[e], A[(e + 1) % 6], Bq[(e + 1) % 6], Bq[e]], n0 = nrm(q4[0], q4[1], q4[2]);
          var mid = [(q4[0][0] + q4[2][0]) / 2, (q4[0][1] + q4[2][1]) / 2 - .75, (q4[0][2] + q4[2][2]) / 2];
          if (n0[0] * mid[0] + n0[1] * mid[1] + n0[2] * mid[2] < 0) { q4 = [q4[3], q4[2], q4[1], q4[0]]; n0 = [-n0[0], -n0[1], -n0[2]]; }
          var gls = cab && (e === 2 || e === 4 || (e === 3 && Math.abs(PR[k][2] - PR[k + 1][2]) > .15));
          quad(q4[0], q4[1], q4[2], q4[3], n0, gls ? 9 : 8);
        }
      }
      [rings[0], rings[rings.length - 1]].forEach(function (Rr, i) { var nz = i ? -1 : 1; quad(Rr[0], Rr[1], Rr[2], Rr[5], [0, 0, nz], 8); });
      [[-.8, 1.3], [.8, 1.3], [-.8, -1.35], [.8, -1.35]].forEach(function (wq) { box(wq[0], wq[1], .11, .31, 0, .62, 2); });
      box(-.6, 2.11, .14, .02, .66, .76, 10); box(.6, 2.11, .14, .02, .66, .76, 10);
      self.carMesh = { buf: gl.createBuffer(), n: V.length / 9, ibuf: gl.createBuffer() };
      gl.bindBuffer(gl.ARRAY_BUFFER, self.carMesh.buf); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(V), gl.STATIC_DRAW);
    })(this);
    if (meta.roads) {                                // the road network the cars drive on (build_realistic.py)
      var selfR = this;
      fetch(this.base + "roads.json" + ver).then(function (r) { return r.json(); }).then(function (j) { selfR._initTraffic(j.roads); }).catch(function () {});
    }
    this.lvFB = gl.createFramebuffer();
    this.quadBuf = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, this.quadBuf);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, 1, 1, -1, -1, 1, 1, -1, 1]), gl.STATIC_DRAW);
  };

  Realistic.prototype._reflTarget = function (w, h) {
    var gl = this.v.gl;
    if (this.rw === w && this.rh === h) return;
    if (this.rTex) { gl.deleteTexture(this.rTex); gl.deleteRenderbuffer(this.rDep); gl.deleteFramebuffer(this.rFB); }
    this.rw = w; this.rh = h;
    this.rTex = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, this.rTex);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, w, h, 0, gl.RGBA, gl.UNSIGNED_BYTE, null);
    [gl.TEXTURE_MIN_FILTER, gl.TEXTURE_MAG_FILTER].forEach(function (k) { gl.texParameteri(gl.TEXTURE_2D, k, gl.LINEAR); });
    [gl.TEXTURE_WRAP_S, gl.TEXTURE_WRAP_T].forEach(function (k) { gl.texParameteri(gl.TEXTURE_2D, k, gl.CLAMP_TO_EDGE); });
    this.rDep = gl.createRenderbuffer(); gl.bindRenderbuffer(gl.RENDERBUFFER, this.rDep);
    gl.renderbufferStorage(gl.RENDERBUFFER, gl.DEPTH_COMPONENT16, w, h);
    this.rFB = gl.createFramebuffer(); gl.bindFramebuffer(gl.FRAMEBUFFER, this.rFB);
    gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, this.rTex, 0);
    gl.framebufferRenderbuffer(gl.FRAMEBUFFER, gl.DEPTH_ATTACHMENT, gl.RENDERBUFFER, this.rDep);
  };

  // water level near the eye: read a block of the current flood frame (depth) + the terrain under it
  Realistic.prototype._levelNear = function (velTex, eyeM) {
    var v = this.v, m = v.meta, gl = v.gl, now = performance.now();
    var key = v.currentFrame + ":" + Math.round(eyeM[0] / 8) + ":" + Math.round(eyeM[2] / 8);
    if (key === this._lvKey || now - this._lvT < 400) return this.level;   // read again only after a move or a new frame
    this._lvKey = key; this._lvT = now;
    var SX = m.width * m.cellsize, SZ = m.height * m.cellsize;
    var cc = Math.round((eyeM[0] / SX + .5) * m.width - .5), rr = Math.round((eyeM[2] / SZ + .5) * m.height - .5);
    gl.bindFramebuffer(gl.FRAMEBUFFER, this.lvFB);
    gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, velTex, 0);
    var best = null;
    if (gl.checkFramebufferStatus(gl.FRAMEBUFFER) === gl.FRAMEBUFFER_COMPLETE) {
      for (var hw of [24, 80, 250]) {
        var x0 = Math.max(0, cc - hw), y0 = Math.max(0, rr - hw), x1 = Math.min(m.width, cc + hw + 1), y1 = Math.min(m.height, rr + hw + 1);
        if (x1 <= x0 || y1 <= y0) break;
        var W = x1 - x0, H = y1 - y0, px = new Uint8Array(W * H * 4), bd = 1e9;
        gl.readPixels(x0, y0, W, H, gl.RGBA, gl.UNSIGNED_BYTE, px);
        for (var y = 0; y < H; y++) for (var x = 0; x < W; x++) {
          var o = (y * W + x) * 4;
          if (px[o + 3] < 128 || px[o + 2] < 3) continue;
          var dd = (x0 + x - cc) * (x0 + x - cc) + (y0 + y - rr) * (y0 + y - rr);
          if (dd >= bd) continue;
          var u = (x0 + x + .5) / m.width, vv = (y0 + y + .5) / m.height;
          var s = sampleHeight(v.heightData, m.width, m.height, u, vv);
          bd = dd; best = m.z_min + s.z * (m.z_max - m.z_min) + px[o + 2] / 255 * (m.h_max || 0);
        }
        if (best !== null) break;
      }
    }
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    this.level = best;
    return best;
  };

  // which trees, at which detail, and which building tiles: redone when the eye moves or turns
  Realistic.prototype._cull = function (eyeM, fw) {
    var key = Math.round(eyeM[0] / 6) + ":" + Math.round(eyeM[2] / 6) + ":" + Math.round(Math.atan2(fw[0], fw[2]) * 8) + ":" + this.quality + ":" + (this.v.useSatellite ? 1 : 0);
    if (key === this._cullKey) return;
    this._cullKey = key;
    var gl = this.v.gl, T = this.trees, L = this.lods, i, sc = this.quality === 0 ? .6 : 1;
    var lists = L.map(function () { return []; });
    var ex = eyeM[0], ez = eyeM[2];
    for (i = 0; i < this.nT; i++) {
      var x = T[4 * i], z = T[4 * i + 2], dx = x - ex, dz = z - ez, d2 = dx * dx + dz * dz;
      if (d2 > L[3].dist * L[3].dist * sc * sc) continue;
      var d = Math.sqrt(d2);
      if (d > 30 && dx * fw[0] + dz * fw[2] < -(d * .5 + 20)) continue;   // behind the eye
      for (var k = 0; k < 4; k++) if (d < L[k].dist * sc) { lists[k].push(x, T[4 * i + 1], z, T[4 * i + 3]); break; }
    }
    L.forEach(function (l, k) {
      gl.bindBuffer(gl.ARRAY_BUFFER, l.ibuf); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(lists[k]), gl.DYNAMIC_DRAW);
      l.count = lists[k].length / 4;
    });
    // main geometry (walls, roofs, landmarks, bridges) far; small details (chimneys, eaves, streets, merlons,
    // railings) only near: phones 700 / 200 m, a slow computer 3000 / 600 m, otherwise 3000 / 1200 m
    // (with "Satellite" off no photo stands in for the buildings left out, so phones draw them to 1800 m)
    var R = this.quality === 0 ? (this.v.useSatellite ? 700 : 1800) : 3000, Rd = this.quality === 0 ? 200 : this.quality === 1 ? 600 : 1200, tl = [];
    function pick(list, r) {
      list.forEach(function (t) {
        var dx = t[0] - ex, dz = t[1] - ez, d = Math.hypot(dx, dz);
        if (d > r + 150) return;
        if (d > 300 && dx * fw[0] + dz * fw[2] < -(d * .5 + 150)) return;
        tl.push(t);
      });
    }
    pick(this.tiles, R); pick(this.dtiles, Rd);
    this.drawTiles = tl;
    if (this.parked && this.carKinds) {             // parked cars near enough, sorted by body
      var P = this.parked, n = P.length / 9, lists = this.carKinds.map(function () { return []; }), Rc = this.quality === 0 ? 260 : 1400;
      for (var j = 0; j < n; j++) {
        var dx = P[9 * j] - ex, dz = P[9 * j + 2] - ez;
        if (dx * dx + dz * dz > Rc * Rc) continue;
        lists[P[9 * j + 5]].push(P[9 * j], P[9 * j + 1], P[9 * j + 2], P[9 * j + 3], P[9 * j + 4], P[9 * j + 6], P[9 * j + 7], P[9 * j + 8]);
      }
      this.carKinds.forEach(function (kd, k) {
        gl.bindBuffer(gl.ARRAY_BUFFER, kd.ibuf); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(lists[k]), gl.DYNAMIC_DRAW); kd.count = lists[k].length / 8;
      });
    }
  };

  Realistic.prototype._common = function (p, U) {
    var gl = this.v.gl;
    gl.useProgram(p);
    gl.uniform1f(p.u("uT"), U.T); gl.uniform3fv(p.u("uEye"), U.eyeM); gl.uniform1f(p.u("uClip"), U.clip);
    gl.uniform1f(p.u("uDay"), U.day); gl.uniform1f(p.u("uStorm"), U.storm);
    gl.uniform1f(p.u("uCloud"), U.cloud); gl.uniform1f(p.u("uTurb"), U.turb);
    gl.uniformMatrix4fv(p.u("u_mvp"), false, U.mvp);
    gl.uniform1f(p.u("u_m2w"), U.m2w); gl.uniform1f(p.u("u_ky"), U.ky); gl.uniform1f(p.u("u_zmin"), U.zmin);
    gl.uniform3fv(p.u("uSunL"), U.sunL); gl.uniform1f(p.u("uSunK"), U.sunK); gl.uniform1f(p.u("uRainNow"), U.rainNow);
    gl.uniform1f(p.u("uMist"), U.mist); gl.uniform1f(p.u("uMistZ"), U.mistZ); gl.uniform1f(p.u("uWet"), U.wet);
    gl.uniform1f(p.u("uGust"), U.gust); gl.uniform1f(p.u("uWL"), U.wl == null ? -1e4 : U.wl);
    gl.uniform1f(p.u("uSeason"), U.season || 0);
    var sm = U.sm;
    gl.uniform1f(p.u("uHasSM"), sm ? 1 : 0);
    if (sm && p.u("uSM0")) {
      gl.activeTexture(gl.TEXTURE6); gl.bindTexture(gl.TEXTURE_2D, sm[0].tex); gl.uniform1i(p.u("uSM0"), 6);
      gl.activeTexture(gl.TEXTURE7); gl.bindTexture(gl.TEXTURE_2D, sm[1].tex); gl.uniform1i(p.u("uSM1"), 7);
      gl.uniformMatrix4fv(p.u("uLM0"), false, sm[0].lm); gl.uniformMatrix4fv(p.u("uLM1"), false, sm[1].lm);
      gl.uniform4f(p.u("uSMb"), sm[0].bias, sm[1].bias, sm[0].nofs, sm[1].nofs); gl.uniform2f(p.u("uSMr"), sm[0].res, sm[1].res);
    }
  };
  // ---- traffic: cars follow the OpenStreetMap roads, keep to the right, take a connected road at each end
  var CAR_PAL = [[.55, .56, .58], [.55, .56, .58], [.86, .86, .85], [.86, .86, .85], [.05, .05, .06], [.05, .05, .06], [.12, .20, .42], [.55, .06, .06], [.30, .32, .30]];
  Realistic.prototype._initTraffic = function (raw) {
    // no walking people: in an operational flood tool they read as a game (Diogo, 27 Dec 2026)
    raw = raw.filter(function (r) { return !r.w || r.c === "living_street"; });
    var R = raw.map(function (r) {
      var p = new Float32Array(r.p), n = p.length / 3, L = new Float32Array(n);
      for (var i = 1; i < n; i++) L[i] = L[i - 1] + Math.hypot(p[3 * i] - p[3 * i - 3], p[3 * i + 2] - p[3 * i - 1]);
      var fast = /primary|secondary|trunk/.test(r.c);
      return { p: p, n: n, L: L, len: L[n - 1], one: !!r.o, v: fast ? 12 : /tertiary/.test(r.c) ? 10 : 7.5, lane: fast ? 1.8 : /tertiary/.test(r.c) ? 1.5 : 1.15,
               mx: (p[0] + p[3 * n - 3]) / 2, mz: (p[2] + p[3 * n - 1]) / 2 };
    }).filter(function (r) { return r.len > 6; });
    var E = {};
    function key(x, z) { return Math.round(x / 3) + ":" + Math.round(z / 3); }
    R.forEach(function (r, i) {
      [[0, true], [r.n - 1, false]].forEach(function (e) {
        var k = key(r.p[3 * e[0]], r.p[3 * e[0] + 2]); (E[k] = E[k] || []).push([i, e[1]]);
      });
    });
    this.traffic = { R: R, E: E, key: key, cars: [], n: MOBILE ? 18 : 70, last: 0 };
  };
  var SHIRTS = [[.70, .70, .68], [.12, .16, .30], [.45, .08, .08], [.10, .25, .18], [.55, .45, .30], [.85, .84, .80], [.20, .20, .22], [.60, .35, .15], [.30, .40, .55]];
  Realistic.prototype._initPeople = function (raw) {
    var R = raw.map(function (r) {
      var p = new Float32Array(r.p), n = p.length / 3, L = new Float32Array(n);
      for (var i = 1; i < n; i++) L[i] = L[i - 1] + Math.hypot(p[3 * i] - p[3 * i - 3], p[3 * i + 2] - p[3 * i - 1]);
      var side = r.w ? .9 : /primary|secondary|trunk/.test(r.c) ? 5.2 : /tertiary/.test(r.c) ? 4.2 : 3.3;   // pavement
      return { p: p, n: n, L: L, len: L[n - 1], side: side, w: !!r.w, mx: (p[0] + p[3 * n - 3]) / 2, mz: (p[2] + p[3 * n - 1]) / 2 };
    }).filter(function (r) { return r.len > 4 && Math.hypot(r.mx, r.mz + 60) < 1100; });
    var E = {}; function key(x, z) { return Math.round(x / 3) + ":" + Math.round(z / 3); }
    R.forEach(function (r, i) { [[0, true], [r.n - 1, false]].forEach(function (e) { var k = key(r.p[3 * e[0]], r.p[3 * e[0] + 2]); (E[k] = E[k] || []).push([i, e[1]]); }); });
    this.people = { R: R, E: E, key: key, ps: [], n: MOBILE ? 40 : 160, last: 0 };
  };
  Realistic.prototype._walkers = function (now, eyeM) {
    var P = this.people; if (!P || !P.R.length) return 0;
    var dt = P.last ? Math.min(.1, (now - P.last) / 1000) : 0; P.last = now;
    function spawn(c, far) {
      for (var t = 0; t < 60; t++) {
        var i = Math.floor(Math.random() * P.R.length), r = P.R[i], d = Math.hypot(r.mx - eyeM[0], r.mz - eyeM[2]);
        if (d > 260 || (far && d < 60)) continue;
        if (!r.w && Math.random() < .5) continue;    // more people in the pedestrian streets
        c.r = i; c.dir = Math.random() < .5 ? 1 : -1; c.s = Math.random() * r.len; c.v = 1.1 + .5 * Math.random();
        c.off = (Math.random() < .5 ? 1 : -1) * (r.side + (Math.random() - .5) * (r.w ? 1.2 : .8)); c.col = SHIRTS[Math.floor(Math.random() * SHIRTS.length)];
        return true;
      }
      return false;
    }
    while (P.ps.length < P.n) { var c0 = {}; if (!spawn(c0, false)) break; P.ps.push(c0); }
    var out = new Float32Array(P.ps.length * 9), k = 0;
    P.ps.forEach(function (c) {
      var r = P.R[c.r];
      c.s += c.v * dt * c.dir;
      if (c.s < 0 || c.s > r.len) {
        var atEnd = c.s > r.len, ex = r.p[atEnd ? 3 * r.n - 3 : 0], ez = r.p[atEnd ? 3 * r.n - 1 : 2];
        var opts = (P.E[P.key(ex, ez)] || []).filter(function (o) { return o[0] !== c.r; });
        if (opts.length) { var o = opts[Math.floor(Math.random() * opts.length)]; c.r = o[0]; r = P.R[c.r]; c.dir = o[1] ? 1 : -1; c.s = o[1] ? 0 : r.len; c.off = Math.sign(c.off) * r.side; }
        else { c.dir = -c.dir; c.s = Math.max(0, Math.min(r.len, c.s)); }
      }
      if (Math.hypot(r.mx - eyeM[0], r.mz - eyeM[2]) > 360) { spawn(c, true); r = P.R[c.r]; }
      var L = r.L, lo = 0, hi = r.n - 1;
      while (hi - lo > 1) { var md = (lo + hi) >> 1; if (L[md] <= c.s) lo = md; else hi = md; }
      var f = (c.s - L[lo]) / Math.max(1e-3, L[hi] - L[lo]), p = r.p;
      var x = p[3 * lo] + (p[3 * hi] - p[3 * lo]) * f, y = p[3 * lo + 1] + (p[3 * hi + 1] - p[3 * lo + 1]) * f, z = p[3 * lo + 2] + (p[3 * hi + 2] - p[3 * lo + 2]) * f;
      var sx = p[3 * hi] - p[3 * lo], sz = p[3 * hi + 2] - p[3 * lo + 2], sl = Math.hypot(sx, sz) || 1; sx /= sl; sz /= sl;
      var hx = sx * c.dir, hz = sz * c.dir;
      out.set([x - sz * c.off, y + .03, z + sx * c.off, hx, hz, c.v, c.col[0], c.col[1], c.col[2]], k); k += 9;
    });
    var gl = this.v.gl;
    gl.bindBuffer(gl.ARRAY_BUFFER, this.personMesh.ibuf); gl.bufferData(gl.ARRAY_BUFFER, out, gl.DYNAMIC_DRAW);
    return P.ps.length;
  };
  Realistic.prototype._spawn = function (c, eyeM, far) {
    var T = this.traffic, R = T.R, tries = 0;
    while (tries++ < 60) {
      var i = Math.floor(Math.random() * R.length), r = R[i], d = Math.hypot(r.mx - eyeM[0], r.mz - eyeM[2]);
      if (d > 450 || (far && d < 120)) continue;
      c.r = i; c.dir = r.one || Math.random() < .5 ? 1 : -1; c.s = Math.random() * r.len; c.v = r.v * (.8 + .4 * Math.random());
      c.col = CAR_PAL[Math.floor(Math.random() * CAR_PAL.length)]; return true;
    }
    return false;
  };
  Realistic.prototype._traffic = function (now, eyeM) {
    var T = this.traffic; if (!T || !T.R.length) return 0;
    var dt = T.last ? Math.min(.1, (now - T.last) / 1000) : 0; T.last = now;
    while (T.cars.length < T.n) { var c0 = {}; if (!this._spawn(c0, eyeM, false)) break; T.cars.push(c0); }
    var out = new Float32Array(T.cars.length * 8), k = 0, self = this;
    T.cars.forEach(function (c) {
      var r = T.R[c.r];
      c.s += c.v * dt * c.dir;
      if (c.s < 0 || c.s > r.len) {                  // the end of this way: on to a connected one
        var atEnd = c.s > r.len, ex = r.p[atEnd ? 3 * r.n - 3 : 0], ez = r.p[atEnd ? 3 * r.n - 1 : 2];
        var opts = (T.E[T.key(ex, ez)] || []).filter(function (o) { return o[0] !== c.r && (!T.R[o[0]].one || o[1]); });
        if (opts.length) {
          var o = opts[Math.floor(Math.random() * opts.length)], nr = T.R[o[0]];
          c.r = o[0]; c.dir = o[1] ? 1 : -1; c.s = o[1] ? 0 : nr.len; r = nr;
        } else if (!r.one) { c.dir = -c.dir; c.s = Math.max(0, Math.min(r.len, c.s)); }
        else self._spawn(c, eyeM, true), r = T.R[c.r];
      }
      if (Math.hypot(r.mx - eyeM[0], r.mz - eyeM[2]) > 650) { self._spawn(c, eyeM, true); r = T.R[c.r]; }
      var L = r.L, lo = 0, hi = r.n - 1;
      while (hi - lo > 1) { var md = (lo + hi) >> 1; if (L[md] <= c.s) lo = md; else hi = md; }
      var f = (c.s - L[lo]) / Math.max(1e-3, L[hi] - L[lo]), p = r.p;
      var x = p[3 * lo] + (p[3 * hi] - p[3 * lo]) * f, y = p[3 * lo + 1] + (p[3 * hi + 1] - p[3 * lo + 1]) * f, z = p[3 * lo + 2] + (p[3 * hi + 2] - p[3 * lo + 2]) * f;
      var hx = (p[3 * hi] - p[3 * lo]) * c.dir, hz = (p[3 * hi + 2] - p[3 * lo + 2]) * c.dir, hl = Math.hypot(hx, hz) || 1;
      hx /= hl; hz /= hl;
      c.hx = c.hx == null ? hx : c.hx + (hx - c.hx) * Math.min(1, dt * 6); c.hz = c.hz == null ? hz : c.hz + (hz - c.hz) * Math.min(1, dt * 6);
      var nl = Math.hypot(c.hx, c.hz) || 1, fx = c.hx / nl, fz = c.hz / nl, lane = r.one ? 0 : r.lane;
      out.set([x - fz * lane, y, z + fx * lane, fx, fz, c.col[0], c.col[1], c.col[2]], k); k += 8;
    });
    var gl = this.v.gl;
    gl.bindBuffer(gl.ARRAY_BUFFER, this.carMesh.ibuf); gl.bufferData(gl.ARRAY_BUFFER, out, gl.DYNAMIC_DRAW);
    var dd = new Float32Array(T.cars.length * 7);
    for (var i = 0; i < T.cars.length; i++) dd.set([out[8 * i], out[8 * i + 1], out[8 * i + 2], out[8 * i + 3], out[8 * i + 4], 4.0, 1.72], 7 * i);
    gl.bindBuffer(gl.ARRAY_BUFFER, this.decalDyn); gl.bufferData(gl.ARRAY_BUFFER, dd, gl.DYNAMIC_DRAW);
    return T.cars.length;
  };

  Realistic.prototype._bindOr = function (p, unit, keep) {
    // a page layer (arrival, hazard, duration, likelihood) is draped into the satellite texture:
    // the town photo would hide it, so it steps aside until the page goes back to depth
    var gl = this.v.gl, o = this.meta && this.meta.ortho, on = !!(this.orTex && o && (keep || (!this.v._draped && this.v.useSatellite)));   // roofs (keep) stay photographic; "Satellite" off = plain ground
    gl.uniform1f(p.u("uHasOr"), on ? 1 : 0);
    if (!on) return;
    gl.activeTexture(gl.TEXTURE0 + unit); gl.bindTexture(gl.TEXTURE_2D, this.orTex); gl.uniform1i(p.u("uOr"), unit);
    gl.uniform4f(p.u("uOrBox"), o.box[0], o.box[1], o.box[2], o.box[3]);
  };
  // the level fields of the two flood frames shown (terrain: wet banks; water: its surface)
  Realistic.prototype._bindLv = function (p, U) {
    var gl = this.v.gl, L = U.lv;
    gl.uniform1f(p.u("uHasL"), L ? 1 : 0);
    if (!L) return;
    gl.activeTexture(gl.TEXTURE4); gl.bindTexture(gl.TEXTURE_2D, L.a); gl.uniform1i(p.u("uLa"), 4);
    gl.activeTexture(gl.TEXTURE5); gl.bindTexture(gl.TEXTURE_2D, L.b); gl.uniform1i(p.u("uLb"), 5);
    gl.uniform1f(p.u("uL0"), L.l0); gl.uniform1f(p.u("uLs"), L.ls); gl.uniform1f(p.u("uMs"), L.ms);
    gl.uniform2f(p.u("uGWH"), L.gw, L.gh); gl.uniform1f(p.u("uFrac"), this.v.timeFrac || 0);
  };
  // the same level fields for the boats (vertex shader), on units 8 and 9: the city pass already uses 0-7
  Realistic.prototype._bindBoatLv = function (p, U) {
    var gl = this.v.gl, L = U.lv, m = this.v.meta;
    if (this._bu === undefined) this._bu = gl.getParameter(gl.MAX_COMBINED_TEXTURE_IMAGE_UNITS) >= 10 && gl.getParameter(gl.MAX_VERTEX_TEXTURE_IMAGE_UNITS) >= 2;
    var ok = !!(L && this._bu && p.u("uBLa"));
    gl.uniform1f(p.u("uBHas"), ok ? 1 : 0);
    if (!ok) return;
    gl.activeTexture(gl.TEXTURE8); gl.bindTexture(gl.TEXTURE_2D, L.a); gl.uniform1i(p.u("uBLa"), 8);
    gl.activeTexture(gl.TEXTURE9); gl.bindTexture(gl.TEXTURE_2D, L.b); gl.uniform1i(p.u("uBLb"), 9);
    gl.activeTexture(gl.TEXTURE0);
    gl.uniform1f(p.u("uBL0"), L.l0); gl.uniform1f(p.u("uBLs"), L.ls); gl.uniform1f(p.u("uBMs"), L.ms);
    gl.uniform2f(p.u("uBGWH"), L.gw, L.gh); gl.uniform1f(p.u("uBFr"), this.v.timeFrac || 0);
    gl.uniform2f(p.u("uBSpan"), m.width * m.cellsize, m.height * m.cellsize); gl.uniform2f(p.u("uBWH"), m.width, m.height);
  };
  function newTex(gl, w, h, filter) {
    var t = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, t);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, w, h, 0, gl.RGBA, gl.UNSIGNED_BYTE, null);
    [gl.TEXTURE_MIN_FILTER, gl.TEXTURE_MAG_FILTER].forEach(function (k) { gl.texParameteri(gl.TEXTURE_2D, k, filter); });
    [gl.TEXTURE_WRAP_S, gl.TEXTURE_WRAP_T].forEach(function (k) { gl.texParameteri(gl.TEXTURE_2D, k, gl.CLAMP_TO_EDGE); });
    return t;
  }
  // Water level field of one flood frame, one texel per terrain-mesh vertex: the level of the steady water
  // (depth >= 5 cm), carried 3 cells (phones 2) outwards through ground lower than 0.5 m above it. The water surface is drawn
  // at this level and the shore is where it meets the ground, so the edge no longer follows the model cells.
  Realistic.prototype._levelTex = function (src) {
    var c = this.lvCache, i;
    for (i = 0; i < c.length; i++) if (c[i].src === src) return c[i].tex;
    var v = this.v, gl = v.gl, m = v.meta, tm = v.terrainMesh, ext = this.inst;
    var ms = Math.max(1, Math.round((m.width - 1) / Math.max(1, tm.meshW - 1))), gw = tm.meshW, gh = tm.meshH;
    if (!this.lvS || this.lvS.w !== gw || this.lvS.h !== gh) {
      if (this.lvS) { gl.deleteTexture(this.lvS.a); gl.deleteTexture(this.lvS.b); c.forEach(function (e) { gl.deleteTexture(e.tex); }); c.length = 0; }
      this.lvS = { w: gw, h: gh, ms: ms, a: newTex(gl, gw, gh, gl.NEAREST), b: newTex(gl, gw, gh, gl.NEAREST) };
      this.lvFB2 = this.lvFB2 || gl.createFramebuffer();
    }
    var out = c.length >= 3 ? c.shift().tex : newTex(gl, gw, gh, gl.NEAREST);
    var l0 = m.z_min - 2, ls = (m.z_max + (m.h_max || 0) + 2) - l0, self = this;
    this.lvInfo = { l0: l0, ls: ls, ms: ms, gw: gw, gh: gh };
    gl.disable(gl.DEPTH_TEST); gl.disable(gl.BLEND);
    gl.bindFramebuffer(gl.FRAMEBUFFER, this.lvFB2); gl.viewport(0, 0, gw, gh);
    var n = MOBILE ? 2 : 3, srcT = null;
    for (i = 0; i <= n; i++) {
      var dst = i === n ? out : (i % 2 ? this.lvS.b : this.lvS.a);
      gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, dst, 0);
      var p = i ? this.P.lvDil : this.P.lvInit;
      gl.useProgram(p);
      gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, src); gl.uniform1i(p.u("uV"), 0);
      gl.activeTexture(gl.TEXTURE1); gl.bindTexture(gl.TEXTURE_2D, v.heightmapTex); gl.uniform1i(p.u("uHm"), 1);
      gl.activeTexture(gl.TEXTURE2); gl.bindTexture(gl.TEXTURE_2D, srcT || v.heightmapTex); gl.uniform1i(p.u("uS"), 2);
      gl.uniform2f(p.u("uTx"), 1 / m.width, 1 / m.height); gl.uniform2f(p.u("uWH"), m.width, m.height);
      gl.uniform2f(p.u("uGTx"), 1 / gw, 1 / gh); gl.uniform1f(p.u("uMs"), ms); gl.uniform1f(p.u("uHmax"), m.h_max || 0);
      gl.uniform1f(p.u("uZr"), m.z_max - m.z_min); gl.uniform1f(p.u("uZmin"), m.z_min);
      gl.uniform1f(p.u("uL0"), l0); gl.uniform1f(p.u("uLs"), ls);
      gl.bindBuffer(gl.ARRAY_BUFFER, this.quadBuf); var ls2 = [attr(gl, p, "a_pos", 2, 0, 0, false, ext)];
      gl.drawArrays(gl.TRIANGLES, 0, 6); off(gl, ls2, ext);
      srcT = dst;
    }
    gl.bindFramebuffer(gl.FRAMEBUFFER, null); gl.enable(gl.DEPTH_TEST);
    c.push({ src: src, tex: out });
    return out;
  };

  function ortho(R, n, f) {
    var o = new Float32Array(16);
    o[0] = 1 / R; o[5] = 1 / R; o[10] = -2 / (f - n); o[14] = -(f + n) / (f - n); o[15] = 1;
    return o;
  }
  // Sun shadows of buildings and trees (computers): a sharp map around the point looked at and a wide one
  // for the town, redrawn only when the view has moved enough or the sun has changed.
  Realistic.prototype._shadows = function (S, U, eyeM, fw) {
    var v = this.v, gl = v.gl, m = v.meta, ext = this.inst;
    if (MOBILE || !this.P.shBld || U.sunK < .03) return null;
    var cam = v.camera, anchor, dM;
    if (cam.ground) { anchor = [eyeM[0] + fw[0] * 90, eyeM[1] - 1.7, eyeM[2] + fw[2] * 90]; dM = 120; }
    else { var t = cam.target; anchor = [t[0] / U.m2w, t[1] / U.ky + U.zmin, t[2] / U.m2w]; dM = cam.distance / U.m2w; }
    var Rs = [Math.max(110, Math.min(650, dM * .75)), Math.max(1000, Math.min(4200, dM * 2.8))], res = 2048;
    if (!this.sm) this.sm = [0, 1].map(function () {
      var tex = newTex(gl, res, res, gl.NEAREST), fb = gl.createFramebuffer(), rb = gl.createRenderbuffer();
      gl.bindRenderbuffer(gl.RENDERBUFFER, rb); gl.renderbufferStorage(gl.RENDERBUFFER, gl.DEPTH_COMPONENT16, res, res);
      gl.bindFramebuffer(gl.FRAMEBUFFER, fb);
      gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, tex, 0);
      gl.framebufferRenderbuffer(gl.FRAMEBUFFER, gl.DEPTH_ATTACHMENT, gl.RENDERBUFFER, rb);
      gl.bindFramebuffer(gl.FRAMEBUFFER, null);
      return { tex: tex, fb: fb, res: res, key: null, lm: null, bias: 0, nofs: 0 };
    });
    var L = U.sunL, self = this, W2M = new Float32Array([1 / U.m2w, 0, 0, 0, 0, 1 / U.ky, 0, 0, 0, 0, 1 / U.m2w, 0, 0, U.zmin, 0, 1]);
    for (var k = 0; k < 2; k++) {
      var c = this.sm[k], R = Rs[k], step = R * (k ? .12 : .15);
      var C = [Math.round(anchor[0] / step) * step, anchor[1], Math.round(anchor[2] / step) * step];
      var key = C[0] + ":" + C[2] + ":" + Math.round(R / step) + ":" + L.map(function (x) { return x.toFixed(3); }).join(",") + ":" + (this._cullKey || "");
      if (key === c.key) continue;
      c.key = key;
      var up = Math.abs(L[1]) > .99 ? [0, 0, -1] : [0, 1, 0], view = Mat4.create(), lm = Mat4.create(), lmw = Mat4.create();
      Mat4.lookAt(view, [C[0] + L[0] * 3000, C[1] + L[1] * 3000, C[2] + L[2] * 3000], C, up);
      Mat4.multiply(lm, ortho(R, 1, 6000), view); Mat4.multiply(lmw, lm, W2M);
      c.lm = lm; var tx = 2 * R / c.res; c.bias = (tx * 1.2 + .06) / 5999; c.nofs = tx * 1.1;
      gl.bindFramebuffer(gl.FRAMEBUFFER, c.fb); gl.viewport(0, 0, c.res, c.res);
      gl.clearColor(1, 1, 1, 1); gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
      gl.enable(gl.DEPTH_TEST); gl.depthFunc(gl.LEQUAL); gl.disable(gl.BLEND);
      var Us = Object.assign({}, U, { mvp: lmw, sm: null });
      var p = this.P.shBld; this._common(p, Us); this._bindBoatLv(p, Us);
      gl.bindBuffer(gl.ARRAY_BUFFER, this.bBuf);
      var ls = [attr(gl, p, "a_p", 3, 48, 0, false, ext), attr(gl, p, "a_n", 3, 48, 12, false, ext), attr(gl, p, "a_q", 2, 48, 24, false, ext),
                attr(gl, p, "a_m", 1, 48, 32, false, ext), attr(gl, p, "a_t", 3, 48, 36, false, ext)];
      var lim = R * 1.42 + 160;
      this.tiles.concat(k ? [] : this.dtiles).forEach(function (t) {
        if (Math.abs(t[0] - C[0]) < lim && Math.abs(t[1] - C[2]) < lim) gl.drawArrays(gl.TRIANGLES, t[2], t[3]);
      });
      off(gl, ls, ext);
      p = this.P.shTree; this._common(p, Us);
      var mesh = this.lods[2];
      this.lods.forEach(function (l) {
        if (!l.count) return;
        gl.bindBuffer(gl.ARRAY_BUFFER, mesh.buf);
        var a = [attr(gl, p, "a_o", 3, 52, 0, false, ext), attr(gl, p, "a_c", 3, 52, 12, false, ext), attr(gl, p, "a_n", 3, 52, 24, false, ext),
                 attr(gl, p, "a_q", 2, 52, 36, false, ext), attr(gl, p, "a_k", 1, 52, 44, false, ext), attr(gl, p, "a_s", 1, 52, 48, false, ext)];
        gl.bindBuffer(gl.ARRAY_BUFFER, l.ibuf); a.push(attr(gl, p, "a_i", 4, 16, 0, true, ext));
        ext.drawArraysInstancedANGLE(gl.TRIANGLES, 0, mesh.n, l.count);
        off(gl, a, ext);
      });
      if (this.carKinds && this.P.shCar) {         // parked cars cast their sun shadows too
        p = this.P.shCar; this._common(p, Us);
        this.carKinds.forEach(function (kd) {
          if (!kd.count) return;
          gl.bindBuffer(gl.ARRAY_BUFFER, kd.buf);
          var kl = [attr(gl, p, "a_p", 3, 36, 0, false, ext), attr(gl, p, "a_n", 3, 36, 12, false, ext), attr(gl, p, "a_q", 2, 36, 24, false, ext), attr(gl, p, "a_m", 1, 36, 32, false, ext)];
          gl.bindBuffer(gl.ARRAY_BUFFER, kd.ibuf);
          kl.push(attr(gl, p, "a_o", 3, 32, 0, true, ext), attr(gl, p, "a_h", 2, 32, 12, true, ext), attr(gl, p, "a_col", 3, 32, 20, true, ext));
          ext.drawArraysInstancedANGLE(gl.TRIANGLES, 0, kd.n, kd.count);
          off(gl, kl, ext);
        });
      }
    }
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    return this.sm;
  };
  function mix1(a, b, t) { return a + (b - a) * t; }
  function attr(gl, p, name, size, stride, off, inst, ext) {
    var l = p.a(name); if (l < 0) return -1;
    gl.enableVertexAttribArray(l); gl.vertexAttribPointer(l, size, gl.FLOAT, false, stride, off);
    ext.vertexAttribDivisorANGLE(l, inst ? 1 : 0);
    return l;
  }
  function off(gl, ls, ext) { ls.forEach(function (l) { if (l >= 0) { ext.vertexAttribDivisorANGLE(l, 0); gl.disableVertexAttribArray(l); } }); }

  // sky, terrain, buildings, trees (also used mirrored, for the reflection)
  Realistic.prototype._scene = function (S, U) {
    var v = this.v, gl = v.gl, m = v.meta, ext = this.inst, p, ls;
    // sky
    gl.disable(gl.DEPTH_TEST);
    p = this.P.sky; this._common(p, U);
    gl.uniformMatrix4fv(p.u("uIV"), false, U.iv); gl.uniform3fv(p.u("uEyeW"), U.eyeW);
    gl.bindBuffer(gl.ARRAY_BUFFER, this.quadBuf); ls = [attr(gl, p, "a_pos", 2, 0, 0, false, ext)];
    gl.drawArrays(gl.TRIANGLES, 0, 6); off(gl, ls, ext);
    gl.enable(gl.DEPTH_TEST); gl.depthFunc(gl.LEQUAL);
    // terrain
    p = this.P.ter; this._common(p, U);
    var bare = !v.useSatellite && v._draped && v._layerTex;   // "Satellite" off with a page layer: the layer alone on plain ground
    gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, bare || v.satelliteTex || v.hillshadeTex); gl.uniform1i(p.u("uSat"), 0);
    gl.activeTexture(gl.TEXTURE1); gl.bindTexture(gl.TEXTURE_2D, this.hmS || v.heightmapTex); gl.uniform1i(p.u("uHm"), 1);
    gl.uniform2f(p.u("uTx"), 1 / m.width, 1 / m.height); gl.uniform1f(p.u("uZr"), m.z_max - m.z_min);
    gl.uniform1f(p.u("uZmin"), m.z_min); gl.uniform1f(p.u("uCell"), m.cellsize);
    gl.uniform1f(p.u("uHasSat"), bare ? 2 : v.satelliteTex && v.useSatellite ? 1 : 0);
    gl.uniform2f(p.u("uSatTx"), 1 / (m.width * m.cellsize), 1 / (m.height * m.cellsize));   // uv per metre
    this._bindLv(p, U);
    this._bindOr(p, 2);
    gl.bindBuffer(gl.ARRAY_BUFFER, v.terrainVBO);
    ls = [attr(gl, p, "a_position", 3, 20, 0, false, ext), attr(gl, p, "a_texcoord", 2, 20, 12, false, ext)];
    if (U.mirror && this._coarse()) {            // the mirror is blurred by the ripples: a coarse terrain is enough
      gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, this.cIBO);
      gl.drawElements(gl.TRIANGLES, this.cN, this.cType, 0);
    } else this._drawGround(U);
    off(gl, ls, ext);
    // grass near the eye (main view only, close to the ground)
    if (!U.mirror && U.grass && this.P.grass && v.useSatellite) {   // its colour comes from the photo
      var G = this.grass; p = this.P.grass; this._common(p, U);
      gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, this.hmS || v.heightmapTex); gl.uniform1i(p.u("uHm"), 0);
      gl.activeTexture(gl.TEXTURE1); gl.bindTexture(gl.TEXTURE_2D, v.satelliteTex || v.hillshadeTex); gl.uniform1i(p.u("uSat"), 1);
      this._bindOr(p, 2);
      gl.uniform1f(p.u("uHasMask"), this.maskTex ? 1 : 0);
      if (this.maskTex) { gl.activeTexture(gl.TEXTURE3); gl.bindTexture(gl.TEXTURE_2D, this.maskTex); gl.uniform1i(p.u("uMask"), 3); }
      gl.uniform2f(p.u("uC"), Math.round(U.eyeM[0] / G.SP) * G.SP, Math.round(U.eyeM[2] / G.SP) * G.SP);
      gl.uniform2f(p.u("uSpan"), m.width * m.cellsize, m.height * m.cellsize); gl.uniform2f(p.u("uWH"), m.width, m.height);
      gl.uniform1f(p.u("uSp"), G.SP); gl.uniform1f(p.u("uR"), G.R); gl.uniform1f(p.u("uZmin"), m.z_min); gl.uniform1f(p.u("uZr"), m.z_max - m.z_min);
      gl.bindBuffer(gl.ARRAY_BUFFER, G.cb); var gls = [attr(gl, p, "a_c", 3, 0, 0, false, ext)];
      gl.bindBuffer(gl.ARRAY_BUFFER, G.ib); gls.push(attr(gl, p, "a_g", 2, 0, 0, true, ext));
      gl.disable(gl.CULL_FACE);
      ext.drawArraysInstancedANGLE(gl.TRIANGLES, 0, 12, G.n);
      off(gl, gls, ext);
    }
    // buildings (in the flooded-buildings analysis: everything but the shells, which are drawn after the water)
    this._drawBld(S, U, this.imp ? 1 : 0);
    if (this.imp) return;                          // analysis: no cars, people or trees in the way
    if (this.carKinds && this.P.car) {               // parked cars (the shared bodies, instanced)
      p = this.P.car; this._common(p, U); this._cityTex(p, S);
      this.carKinds.forEach(function (kd) {
        if (!kd.count) return;
        gl.uniform1f(p.u("uCarL"), kd.L); gl.uniform1f(p.u("uCarW"), kd.W);
        gl.bindBuffer(gl.ARRAY_BUFFER, kd.buf);
        var kl = [attr(gl, p, "a_p", 3, 36, 0, false, ext), attr(gl, p, "a_n", 3, 36, 12, false, ext), attr(gl, p, "a_q", 2, 36, 24, false, ext), attr(gl, p, "a_m", 1, 36, 32, false, ext)];
        gl.bindBuffer(gl.ARRAY_BUFFER, kd.ibuf);
        kl.push(attr(gl, p, "a_o", 3, 32, 0, true, ext), attr(gl, p, "a_h", 2, 32, 12, true, ext), attr(gl, p, "a_col", 3, 32, 20, true, ext));
        ext.drawArraysInstancedANGLE(gl.TRIANGLES, 0, kd.n, kd.count);
        off(gl, kl, ext);
      });
    }
    if (!U.mirror && U.nCars && this.P.car) {         // moving traffic
      p = this.P.car; this._common(p, U); this._cityTex(p, S);
      var cm = this.carMesh, k0 = this.carKinds && this.carKinds[0];
      gl.uniform1f(p.u("uCarL"), k0 ? k0.L : 0); gl.uniform1f(p.u("uCarW"), k0 ? k0.W : 0);
      gl.bindBuffer(gl.ARRAY_BUFFER, cm.buf);
      var cl = [attr(gl, p, "a_p", 3, 36, 0, false, ext), attr(gl, p, "a_n", 3, 36, 12, false, ext), attr(gl, p, "a_q", 2, 36, 24, false, ext), attr(gl, p, "a_m", 1, 36, 32, false, ext)];
      gl.bindBuffer(gl.ARRAY_BUFFER, cm.ibuf);
      cl.push(attr(gl, p, "a_o", 3, 32, 0, true, ext), attr(gl, p, "a_h", 2, 32, 12, true, ext), attr(gl, p, "a_col", 3, 32, 20, true, ext));
      ext.drawArraysInstancedANGLE(gl.TRIANGLES, 0, cm.n, U.nCars);
      off(gl, cl, ext);
    }
    if (!U.mirror && U.nPeople && this.P.people) {     // people walking
      p = this.P.people; this._common(p, U); this._cityTex(p, S);
      var pm = this.personMesh;
      gl.bindBuffer(gl.ARRAY_BUFFER, pm.buf);
      var pl = [attr(gl, p, "a_p", 3, 28, 0, false, ext), attr(gl, p, "a_n", 3, 28, 12, false, ext), attr(gl, p, "a_m", 1, 28, 24, false, ext)];
      gl.bindBuffer(gl.ARRAY_BUFFER, pm.ibuf);
      pl.push(attr(gl, p, "a_o", 3, 36, 0, true, ext), attr(gl, p, "a_h", 3, 36, 12, true, ext), attr(gl, p, "a_col", 3, 36, 24, true, ext));
      ext.drawArraysInstancedANGLE(gl.TRIANGLES, 0, pm.n, U.nPeople);
      off(gl, pl, ext);
    }
    if (!U.mirror && this.P.decal && (this.decalStatic || U.nCars)) {   // contact shadows under the cars
      p = this.P.decal; this._common(p, U); gl.uniform1f(p.u("uK"), mix1(.75, 1., 1. - U.sunK * .3));
      gl.enable(gl.BLEND); gl.blendFunc(gl.DST_COLOR, gl.ZERO); gl.depthMask(false);
      gl.enable(gl.POLYGON_OFFSET_FILL); gl.polygonOffset(-2, -2);
      var self2 = this;
      [[this.decalStatic && this.decalStatic.buf, this.decalStatic && this.decalStatic.n], [this.decalDyn, U.nCars]].forEach(function (d) {
        if (!d[0] || !d[1]) return;
        gl.bindBuffer(gl.ARRAY_BUFFER, self2.decalQuad); var dl = [attr(gl, p, "a_c", 2, 0, 0, false, ext)];
        gl.bindBuffer(gl.ARRAY_BUFFER, d[0]);
        dl.push(attr(gl, p, "a_o", 3, 28, 0, true, ext), attr(gl, p, "a_h", 2, 28, 12, true, ext), attr(gl, p, "a_s", 2, 28, 20, true, ext));
        ext.drawArraysInstancedANGLE(gl.TRIANGLES, 0, 6, d[1]);
        off(gl, dl, ext);
      });
      gl.disable(gl.POLYGON_OFFSET_FILL); gl.depthMask(true); gl.disable(gl.BLEND);
    }
    // trees
    p = this.P.tree; this._common(p, U); this._cityTex(p, S);
    var self = this;
    this.lods.forEach(function (l, k) {
      if (!l.count) return;
      var mesh = (U.mirror && k === 0) ? self.lods[1] : l;
      gl.bindBuffer(gl.ARRAY_BUFFER, mesh.buf);
      var a = [attr(gl, p, "a_o", 3, 52, 0, false, ext), attr(gl, p, "a_c", 3, 52, 12, false, ext), attr(gl, p, "a_n", 3, 52, 24, false, ext),
               attr(gl, p, "a_q", 2, 52, 36, false, ext), attr(gl, p, "a_k", 1, 52, 44, false, ext), attr(gl, p, "a_s", 1, 52, 48, false, ext)];
      gl.bindBuffer(gl.ARRAY_BUFFER, l.ibuf);
      a.push(attr(gl, p, "a_i", 4, 16, 0, true, ext));
      ext.drawArraysInstancedANGLE(gl.TRIANGLES, 0, mesh.n, l.count);
      off(gl, a, ext);
    });
  };
  Realistic.prototype._drawBld = function (S, U, imp) {
    var gl = this.v.gl, ext = this.inst, p = this.P.bld;
    this._common(p, U); this._cityTex(p, S); this._bindBoatLv(p, U);
    gl.uniform1f(p.u("uImp"), imp);
    gl.bindBuffer(gl.ARRAY_BUFFER, this.bBuf);
    var ls = [attr(gl, p, "a_p", 3, 48, 0, false, ext), attr(gl, p, "a_n", 3, 48, 12, false, ext), attr(gl, p, "a_q", 2, 48, 24, false, ext),
              attr(gl, p, "a_m", 1, 48, 32, false, ext), attr(gl, p, "a_t", 3, 48, 36, false, ext)];
    this.drawTiles.forEach(function (t) { gl.drawArrays(gl.TRIANGLES, t[2], t[3]); });
    off(gl, ls, ext);
  };
  // river banks without steps (Diogo, 27 Dec 2026: "a very triangular water-margins contact"). Where the bare-earth
  // model has a steep bank at an angle to its grid, the top of the bank follows the 2 m cells in steps, and the water
  // against it was drawn as a row of teeth. A cell right at such a step (a drop of 1 m or more within 4 m, top and
  // bottom each nearly level, so not an ordinary slope) gets the height of the bank's smoothed line: the share of
  // "top" cells around it, Gaussian over about 2.5 m, moves it between the bottom and the top. The bank stays as
  // steep and both sides keep their own heights. Only the ground as drawn and the water's shore line use this: the
  // water level and depth still come from the model's own heights (the level field keeps the original texture).
  Realistic.prototype._smoothShore = function () {
    var v = this.v, m = v.meta, gl = v.gl, hd = v.heightData, tm = v.terrainMesh;
    if (!hd || !tm || !m) return;
    var W = m.width, H = m.height, S = this._shore, i, k, j, q;
    if (!S) {
      var zr = (m.z_max - m.z_min) || 1, N = W * H, z = new Float32Array(N), ok = new Uint8Array(N), x, y, a, b;
      if (hd.length < N * 4) { this._shore = { idx: [], val: [] }; return; }
      for (i = 0; i < N; i++) { z[i] = (hd[i * 4] + hd[i * 4 + 1] / 256) / 255; ok[i] = hd[i * 4 + 2] > 128 ? 1 : 0; }
      var st = .8 / zr, big = 1. / zr, K = [], R = 2, sg = 1.1;
      for (b = -R; b <= R; b++) for (a = -R; a <= R; a++) K.push(a, b, Math.exp(-(a * a + b * b) / (2 * sg * sg)));
      var idx = [], val = [];
      for (y = R; y < H - R; y++) for (x = R; x < W - R; x++) {
        i = y * W + x; if (!ok[i]) continue;
        var c = z[i], mn = c, mx = c;
        for (b = -W; b <= W; b += W) for (a = -1; a <= 1; a++) { q = z[i + b + a]; if (q < mn) mn = q; if (q > mx) mx = q; }
        if (mx - mn < st) continue;
        var lo = 1e9, hi = -1e9, bad = false;
        for (k = 0; k < K.length; k += 3) { j = i + K[k + 1] * W + K[k]; if (!ok[j]) { bad = true; break; } q = z[j]; if (q < lo) lo = q; if (q > hi) hi = q; }
        if (bad || hi - lo < big) continue;
        var mid = (lo + hi) / 2, sl = 0, nl = 0, sh = 0, nh = 0, s = 0, ws = 0;
        for (k = 0; k < K.length; k += 3) { q = z[i + K[k + 1] * W + K[k]]; var w = K[k + 2]; ws += w; if (q > mid) { s += w; sh += q * w; nh += w; } else { sl += q * w; nl += w; } }
        if (!nl || !nh) continue;
        var L = sl / nl, T = sh / nh, g = (T - L) / (hi - lo), f = Math.max(0, Math.min(1, (g - .6) / .2));   // a step, not a slope
        if (f <= 0) continue;
        var t = Math.max(0, Math.min(1, (s / ws - .2) / .6)); t = t * t * (3 - 2 * t);
        var nz = c > mid ? c - (T - L) * (1 - t) : c + (T - L) * t;
        idx.push(i); val.push(c + (nz - c) * f);
      }
      S = this._shore = { idx: idx, val: val, tm: null };
      if (idx.length) {
        var px = new Uint8Array(hd.length); px.set(hd);
        for (k = 0; k < idx.length; k++) { var e = Math.max(0, Math.min(1, val[k])) * 255, r = Math.floor(e), gg = Math.min(255, Math.round((e - r) * 256)); px[idx[k] * 4] = r; px[idx[k] * 4 + 1] = gg; }
        var tx = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, tx);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
        gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false); gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, false);
        gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, W, H, 0, gl.RGBA, gl.UNSIGNED_BYTE, px);
        this.hmS = tx;
      }
    }
    if (S.tm === tm || !S.idx.length) { S.tm = tm; return; }
    S.tm = tm;
    // the viewer's ground mesh: one vertex every stepX cells (as in its buildTerrainMesh)
    var small = /Mobi|Android|iPhone|iPad/i.test(navigator.userAgent) && m.mesh_step_mobile, ms = small ? m.mesh_step_mobile : m.mesh_step;
    var sx = ms ? Math.max(1, ms | 0) : Math.max(1, Math.floor(W / 430)), sy = ms ? Math.max(1, ms | 0) : Math.max(1, Math.floor(H / 310));
    if (Math.floor((W - 1) / sx) + 1 !== tm.meshW || Math.floor((H - 1) / sy) + 1 !== tm.meshH || !tm.verts) return;
    var vb = tm.verts, r0 = 1e9, r1 = -1;
    for (k = 0; k < S.idx.length; k++) {
      i = S.idx[k]; var cx = i % W, cy = (i - cx) / W;
      if (cx % sx || cy % sy) continue;
      var row = cy / sy; vb[(row * tm.meshW + cx / sx) * 5 + 1] = S.val[k] * v.exaggeration;
      if (row < r0) r0 = row; if (row > r1) r1 = row;
    }
    if (r1 < 0) return;
    gl.bindBuffer(gl.ARRAY_BUFFER, v.terrainVBO);
    gl.bufferSubData(gl.ARRAY_BUFFER, r0 * tm.meshW * 20, vb.subarray(r0 * tm.meshW * 5, (r1 + 1) * tm.meshW * 5));
  };
  // ---- flow trails (see FL_*): particle state, trail, drawing
  Realistic.prototype._flowInit = function () {
    var v = this.v, gl = v.gl, R = MOBILE ? 30 : 46, K = MOBILE ? 12 : 22, self = this;
    var F = this.flow = { R: R, K: K, cur: 0, P: [], A: [], FB: [], T: null, TF: null, t: performance.now() };
    var tex = function (w, h, data) {
      var t = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, t);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.NEAREST); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.NEAREST);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, w, h, 0, gl.RGBA, gl.UNSIGNED_BYTE, data); return t;
    };
    var fb = function (t) { var f = gl.createFramebuffer(); gl.bindFramebuffer(gl.FRAMEBUFFER, f); gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, t, 0); return f; };
    var rp = new Uint8Array(R * R * 4); for (var i = 0; i < rp.length; i++) rp[i] = Math.random() * 256 | 0;
    var prev = gl.getParameter(gl.FRAMEBUFFER_BINDING);
    for (var k = 0; k < 2; k++) {
      F.P.push(tex(R, R, rp)); F.A.push(tex(R, R, new Uint8Array(R * R * 4)));
      F.FB.push({ p: fb(F.P[k]), a: fb(F.A[k]) });
    }
    F.T = tex(R * (K + 1), R, null); F.TF = fb(F.T);
    F.PT = tex(2, 1, null); F.PF = fb(F.PT);
    gl.bindFramebuffer(gl.FRAMEBUFFER, prev);
    this.P.flProbe = compile(gl, FL_QVS, FL_PROBE); this.P.flStep = compile(gl, FL_QVS, FL_STEP); this.P.flTrail = compile(gl, FL_QVS, FL_TRAIL); this.P.flDraw = compile(gl, FL_VS, FL_FS);
    var g = [], ids = [];
    for (var j = 0; j < K; j++) [[0, -1, 0], [0, -1, 1], [0, 1, 1], [0, -1, 0], [0, 1, 1], [0, 1, 0]].forEach(function (q) { g.push(j, q[1], q[2]); });
    for (var y = 0; y < R; y++) for (var x = 0; x < R; x++) ids.push(x, y);
    F.gb = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, F.gb); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(g), gl.STATIC_DRAW);
    F.ib = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, F.ib); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(ids), gl.STATIC_DRAW);
    F.qb = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, F.qb); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, 1, 1, -1, -1, 1, 1, -1, 1]), gl.STATIC_DRAW);
  };
  Realistic.prototype._flowFields = function (p, S) {
    var v = this.v, gl = v.gl, m = v.meta;
    gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, S.velTex); gl.uniform1i(p.u("uV0"), 0);
    gl.activeTexture(gl.TEXTURE1); gl.bindTexture(gl.TEXTURE_2D, S.velTexNext); gl.uniform1i(p.u("uV1"), 1);
    gl.uniform1f(p.u("uFr"), v.timeFrac || 0); gl.uniform1f(p.u("uHmax"), m.h_max);
    gl.uniform2f(p.u("uRx"), m.vx_min, m.vx_max); gl.uniform2f(p.u("uRy"), m.vy_min, m.vy_max);
    gl.uniform2f(p.u("uSpanM"), m.width * m.cellsize, m.height * m.cellsize);
  };
  Realistic.prototype._drawFlow = function (S, U) {
    var v = this.v, gl = v.gl, m = v.meta, ext = this.inst, c = v.camera, p, l;
    if (!this.flow) this._flowInit();
    var F = this.flow, R = F.R, K = F.K, now = performance.now(), dtw = Math.min(.05, Math.max(0, (now - F.t) / 1000)); F.t = now;
    // scale of the view: pixels per metre at the point looked at
    var spanM = m.height * m.cellsize, SX = m.width * m.cellsize, SZ = spanM, wl = U.wl != null && U.wl > -1e3 ? U.wl : m.z_min;
    var dist = Math.max(c.ground ? 0 : c.distance * spanM, U.eyeM[1] - wl, c.ground ? 12 : 15);
    var cssW = (v.canvas && v.canvas.clientWidth) || innerWidth, cssH = (v.canvas && v.canvas.clientHeight) || innerHeight;
    var ppm = cssH / (2 * dist * Math.tan((c.fov || .9) / 2)), px = S.cw / cssW;
    // speed-up: a current of 0.3 m/s crosses about 60 screen pixels a second, rounded to 1-2-5
    var su = 200 / ppm, nice = [1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000], sp = nice[0];
    for (var i = 0; i < nice.length; i++) if (nice[i] <= su * 1.4) sp = nice[i];
    this.flowSpeedUp = sp;
    // where new particles appear: a square of 1.5 screens around the point looked at (ahead of you at eye level)
    // in a low view the water between you and that point shows too: the square then reaches back towards the eye
    var Wm = 1.5 * Math.max(cssW, cssH) / ppm, tx, tz;
    if (c.ground) { tx = U.eyeM[0] + U.fw[0] * Wm * .45; tz = U.eyeM[2] + U.fw[2] * Wm * .45; }
    else {
      var gx = c.target[0] / U.m2w, gz = c.target[2] / U.m2w, de = Math.hypot(gx - U.eyeM[0], gz - U.eyeM[2]);
      Wm = Math.max(Wm, de * 1.6); tx = U.eyeM[0] + (gx - U.eyeM[0]) * .75; tz = U.eyeM[2] + (gz - U.eyeM[2]) * .75;
      if (de < 1) { tx = gx; tz = gz; }
    }
    Wm = Math.min(Math.max(SX, SZ), Wm);
    var w0x = (tx - Wm / 2) / SX + .5, w0y = (tz - Wm / 2) / SZ + .5, w1x = (tx + Wm / 2) / SX + .5, w1y = (tz + Wm / 2) / SZ + .5;
    var prevFB = gl.getParameter(gl.FRAMEBUFFER_BINDING), vp = gl.getParameter(gl.VIEWPORT), blend = gl.isEnabled(gl.BLEND);
    gl.disable(gl.DEPTH_TEST); gl.disable(gl.BLEND); gl.depthMask(false);
    var nx = 1 - F.cur, seed = Math.random();
    p = this.P.flStep; gl.useProgram(p); this._flowFields(p, S);
    gl.activeTexture(gl.TEXTURE2); gl.bindTexture(gl.TEXTURE_2D, F.P[F.cur]); gl.uniform1i(p.u("uP"), 2);
    gl.activeTexture(gl.TEXTURE3); gl.bindTexture(gl.TEXTURE_2D, F.A[F.cur]); gl.uniform1i(p.u("uA"), 3);
    gl.uniform1f(p.u("uDt"), dtw * sp); gl.uniform1f(p.u("uSeed"), seed); gl.uniform1f(p.u("uDrop"), 0);
    gl.uniform1f(p.u("uAgeK"), dtw); gl.uniform2f(p.u("uW0"), w0x, w0y); gl.uniform2f(p.u("uW1"), w1x, w1y);
    gl.bindBuffer(gl.ARRAY_BUFFER, F.qb); l = attr(gl, p, "a_pos", 2, 0, 0, false, ext);
    gl.viewport(0, 0, R, R);
    gl.bindFramebuffer(gl.FRAMEBUFFER, F.FB[nx].p); gl.uniform1f(p.u("uMode"), 0); gl.drawArrays(gl.TRIANGLES, 0, 6);
    gl.bindFramebuffer(gl.FRAMEBUFFER, F.FB[nx].a); gl.uniform1f(p.u("uMode"), 1); gl.drawArrays(gl.TRIANGLES, 0, 6);
    off(gl, [l], ext); F.cur = nx;
    // the trails: the last 2.4 s of the (sped-up) path, K steps back along the flow
    p = this.P.flTrail; gl.useProgram(p); this._flowFields(p, S);
    gl.activeTexture(gl.TEXTURE2); gl.bindTexture(gl.TEXTURE_2D, F.P[F.cur]); gl.uniform1i(p.u("uP"), 2);
    gl.activeTexture(gl.TEXTURE3); gl.bindTexture(gl.TEXTURE_2D, F.A[F.cur]); gl.uniform1i(p.u("uA"), 3);
    gl.uniform1f(p.u("uH"), sp * 2.4 / K); gl.uniform1f(p.u("uK1"), K + 1); gl.uniform1f(p.u("uR"), R);
    gl.bindBuffer(gl.ARRAY_BUFFER, F.qb); l = attr(gl, p, "a_pos", 2, 0, 0, false, ext);
    gl.bindFramebuffer(gl.FRAMEBUFFER, F.TF); gl.viewport(0, 0, R * (K + 1), R); gl.drawArrays(gl.TRIANGLES, 0, 6);
    off(gl, [l], ext);
    var pr = this._probe;
    if (pr && pr.pend) {                          // the readout under the mouse
      pr.pend = false; p = this.P.flProbe; gl.useProgram(p);
      gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, S.velTex); gl.uniform1i(p.u("uV0"), 0);
      gl.activeTexture(gl.TEXTURE1); gl.bindTexture(gl.TEXTURE_2D, S.velTexNext); gl.uniform1i(p.u("uV1"), 1);
      gl.uniform2f(p.u("uUv"), pr.u, pr.v);
      gl.bindBuffer(gl.ARRAY_BUFFER, F.qb); l = attr(gl, p, "a_pos", 2, 0, 0, false, ext);
      gl.bindFramebuffer(gl.FRAMEBUFFER, F.PF); gl.viewport(0, 0, 2, 1); gl.drawArrays(gl.TRIANGLES, 0, 6); off(gl, [l], ext);
      var px8 = new Uint8Array(8); gl.readPixels(0, 0, 2, 1, gl.RGBA, gl.UNSIGNED_BYTE, px8);
      this._probeShow(px8, v.timeFrac || 0);
    }
    gl.bindFramebuffer(gl.FRAMEBUFFER, prevFB); gl.viewport(vp[0], vp[1], vp[2], vp[3]); gl.enable(gl.DEPTH_TEST);
    // draw
    p = this.P.flDraw; this._common(p, U); this._flowFields(p, S);
    gl.activeTexture(gl.TEXTURE2); gl.bindTexture(gl.TEXTURE_2D, F.T); gl.uniform1i(p.u("uTr"), 2);
    gl.activeTexture(gl.TEXTURE3); gl.bindTexture(gl.TEXTURE_2D, F.P[F.cur]); gl.uniform1i(p.u("uP"), 3);
    gl.activeTexture(gl.TEXTURE4); gl.bindTexture(gl.TEXTURE_2D, F.A[F.cur]); gl.uniform1i(p.u("uA"), 4);
    gl.activeTexture(gl.TEXTURE5); gl.bindTexture(gl.TEXTURE_2D, v.heightmapTex); gl.uniform1i(p.u("uHm"), 5);
    gl.uniform1f(p.u("uZr"), m.z_max - m.z_min); gl.uniform1f(p.u("uK"), K); gl.uniform1f(p.u("uK1"), K + 1); gl.uniform1f(p.u("uR"), R);
    gl.uniform1f(p.u("uPx"), px); gl.uniform2f(p.u("uRes"), S.cw, S.ch); gl.uniform1f(p.u("uVcap"), VEC_SPEED_MAX);
    gl.enable(gl.BLEND); gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA); gl.depthMask(false);
    gl.enable(gl.POLYGON_OFFSET_FILL); gl.polygonOffset(-2, -2);
    gl.bindBuffer(gl.ARRAY_BUFFER, F.gb); var l1 = attr(gl, p, "a_s", 3, 12, 0, false, ext);
    gl.bindBuffer(gl.ARRAY_BUFFER, F.ib); var l2 = attr(gl, p, "a_id", 2, 8, 0, true, ext);
    ext.drawArraysInstancedANGLE(gl.TRIANGLES, 0, K * 6, R * R);
    off(gl, [l1, l2], ext);
    gl.disable(gl.POLYGON_OFFSET_FILL); gl.depthMask(true); if (!blend) gl.disable(gl.BLEND);
  };
  // the readout: speed, the direction the water goes to (compass) and the depth, from FLUXOS, at the point under the mouse
  Realistic.prototype._probeShow = function (q, fr) {
    var m = this.v.meta, t = this._probeTip; if (!t) return;
    var dec = function (o) { var w = q[o + 3] > 127 ? 1 : 0; return { e: (m.vy_min + (m.vy_max - m.vy_min) * q[o + 1] / 255) * w, n: (m.vx_min + (m.vx_max - m.vx_min) * q[o] / 255) * w, d: q[o + 2] / 255 * m.h_max * w, w: w }; };
    var a = dec(0), b = dec(4), e = a.e + (b.e - a.e) * fr, n = a.n + (b.n - a.n) * fr, d = a.d + (b.d - a.d) * fr, sp = Math.hypot(e, n);
    if (d < .05 || (!a.w && !b.w)) { t.hidden = true; return; }
    var en = lang === "en", f = function (x, k) { var s = x.toFixed(k); return en ? s : s.replace(".", ","); };
    var az = (Math.atan2(e, n) * 180 / Math.PI + 360) % 360, pts = en ? ["N", "NE", "E", "SE", "S", "SW", "W", "NW"] : ["N", "NE", "E", "SE", "S", "SO", "O", "NO"];
    t.innerHTML = "<b>" + f(sp, 2) + " m/s</b>" + (sp >= .02 ? " · " + txt("para ", "towards ", "hacia ") + pts[Math.round(az / 45) % 8] + " (" + Math.round(az) + "°)" : " · " + txt("quase parada", "almost still", "casi quieta")) +
      "<br>" + txt("profundidade ", "depth ", "profundidad ") + f(d, 2) + " m · FLUXOS";
    t.style.left = (this._probe.x + 14) + "px"; t.style.top = (this._probe.y + 14) + "px"; t.hidden = false;
  };
  Realistic.prototype._mountProbe = function () {
    var self = this, t = document.createElement("div"), cvs = this.v.canvas;
    t.id = "rv-probe"; t.hidden = true;
    t.style.cssText = "position:fixed;z-index:30;pointer-events:none;background:rgba(12,16,24,.92);color:#e6ebf2;padding:5px 9px;border-radius:5px;" +
      "font:12px/1.35 -apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;border:1px solid rgba(150,165,185,.45);white-space:nowrap";
    document.body.appendChild(t); this._probeTip = t;
    var last = 0;
    if (!cvs) return;
    cvs.addEventListener("mousemove", function (e) {
      if (!self.vecOn || e.buttons) { t.hidden = true; return; }
      var now = performance.now(); if (now - last < 100) return; last = now;
      var hit = self.v.raycastTerrain ? self.v.raycastTerrain(e.clientX, e.clientY) : null;
      if (!hit) { t.hidden = true; return; }
      var asp = self.v.terrainAspect || (self.v.meta.width / self.v.meta.height);
      self._probe = { u: hit[0] / asp + .5, v: hit[2] + .5, x: e.clientX, y: e.clientY, pend: true };
    });
    cvs.addEventListener("mouseleave", function () { t.hidden = true; });
  };
  Realistic.prototype._mountVec = function () {
    var self = this, d = document.createElement("div"), row = document.createElement("div"), b = document.createElement("label"), g = document.createElement("div");
    var st = document.createElement("style");
    st.textContent = "#rv-dock{position:fixed;right:12px;top:60px;z-index:23;display:flex;flex-direction:column;align-items:flex-end;gap:6px;pointer-events:none}" +
      "#rv-dock>*{pointer-events:auto}#rv-dock.compact small{display:none}#rv-dock.short #btn-vec,#rv-dock.short #btn-imp,#rv-dock.short #btn-str{min-width:0!important;padding:7px 10px!important;font-size:13px!important}#rv-dock .rw{display:flex;gap:8px;align-items:center}#rv-dock .rv-ca,#rv-dock .rv-cb{display:flex;flex-direction:column;gap:6px;align-items:inherit}#rv-dock .rv-cb:empty{display:none}#rv-dock .rv-ca>*,#rv-dock .rv-cb>*,#rv-dock>*{flex-shrink:0}" +
      "#rv-dock .rv-mini{max-width:min(300px,calc(100vw - 40px));background:rgba(12,16,24,.80);color:#d9cfae;padding:4px 9px;border-radius:6px;cursor:pointer;" +
      "font:11px/1.35 -apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;border:1px solid rgba(201,138,0,.45);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}" +
      "#rv-dock .rv-mini::before{content:'ⓘ ';color:#f1c36b}#rv-dock .rv-mini.open{white-space:normal}" +
      "#rv-dock #real-label.rv-mini{position:static!important;top:auto!important;bottom:auto!important;left:auto!important;opacity:1!important}" +
      "#btn-vec{padding:6px 11px;border-radius:6px;cursor:pointer;font:600 12px/1.2 -apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;color:#e6ebf2;" +
      "background:rgba(12,16,24,.86);border:1px solid rgba(150,165,185,.45);display:flex;align-items:center;gap:7px;user-select:none}" +
      "#btn-vec input{margin:0;width:14px;height:14px;accent-color:#f03b20;cursor:pointer}" +
      "#vec-leg{background:rgba(12,16,24,.90);color:#e6ebf2;padding:8px 11px;border-radius:6px;font:12px/1.4 -apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;" +
      "border:1px solid rgba(150,165,185,.35);width:230px}#vec-leg b{font-weight:600;display:block;margin-bottom:5px}" +
      "#vec-leg .bar{height:10px;border-radius:2px;border:1px solid #1a1f2b;background:linear-gradient(90deg,#440154,#3b528b,#21918c,#5ec962,#fde725)}" +
      "#vec-leg .ref{display:flex;align-items:center;gap:8px;margin-top:6px;font-size:11px;color:#c3cbd6}#vec-leg .tk{display:flex;justify-content:space-between;font-size:11px;color:#c3cbd6;margin-top:2px}#vec-leg small{display:block;margin-top:5px;color:#aab4c2;font-size:11px}" +
      "@media (max-width:640px){#vec-leg{width:200px;font-size:11px;padding:6px 9px}#vec-leg small{font-size:10px}}";
    document.head.appendChild(st);
    d.id = "rv-dock"; row.className = "rw"; b.id = "btn-vec"; g.id = "vec-leg"; g.hidden = true;
    b.innerHTML = '<input type="checkbox"><span></span>';
    var ck = b.querySelector("input");
    ck.addEventListener("change", function () { self.vecOn = ck.checked; if (!ck.checked && self._probeTip) self._probeTip.hidden = true; self._vecUi(); });
    // at the top, left of the city's "Streets - when and where" panel (Diogo, 27 Dec 2026: at the bottom they sat under
    // the viewer's own hints); the legends hang below the buttons
    row.appendChild(b);
    if (this.impBtn) { this.impBtn.style.position = "static"; row.appendChild(this.impBtn); }
    if (this.strBtn) { this.strBtn.style.position = "static"; row.appendChild(this.strBtn); }
    // two columns: the tick boxes (and the note chip) and the legends; side by side when there is room, else one under the other
    var ca = document.createElement("div"), cb = document.createElement("div");
    ca.className = "rv-ca"; cb.className = "rv-cb";
    ca.appendChild(row); cb.appendChild(g);
    if (this.impLeg) { this.impLeg.style.position = "static"; cb.appendChild(this.impLeg); }
    if (this.strLeg) { this.strLeg.style.position = "static"; cb.appendChild(this.strLeg); }
    d.appendChild(ca); d.appendChild(cb);
    document.body.appendChild(d); this.dock = d; this.dockRow = row; this.dockA = ca; this.dockB = cb;
    this.vecBtn = b; this.vecCk = ck; this.vecLeg = g; this._vecUi();
    window.addEventListener("hashchange", function () { self._vecUi(); });
  };
  Realistic.prototype._vecUi = function () {
    var b = this.vecBtn, g = this.vecLeg; if (!b) return;
    b.hidden = !this.on; this.vecCk.checked = !!this.vecOn;
    b.querySelector("span").textContent = txt("Corrente", "Current", "Corriente");
    b.title = txt("Partículas levadas pela corrente calculada pelo FLUXOS no instante mostrado, com o rasto do seu caminho", "Particles carried by the current computed by FLUXOS at the time shown, with the trail of their path",
      "Partículas llevadas por la corriente calculada por FLUXOS en el instante mostrado, con el rastro de su camino");
    g.hidden = !(this.on && this.vecOn);
    var s = this.flowSpeedUp || null, en = lang === "en";
    var f = function (x, n) { var t = x.toFixed(n == null ? 1 : n); return en ? t : t.replace(".", ","); };
    g.innerHTML = "<b>" + txt("Corrente (modelo FLUXOS)", "Current (FLUXOS model)", "Corriente (modelo FLUXOS)") + "</b>" +
      '<div class="bar"></div><div class="tk"><span>0</span><span>' + f(.25, 2) + "</span><span>" + f(.5) + "</span><span>" + f(.75, 2) + "</span><span>≥ " + f(VEC_SPEED_MAX) + " m/s</span></div>" +
      (s ? '<div class="ref">' + txt("Movimento acelerado ×" + s, "Motion sped up ×" + s, "Movimiento acelerado ×" + s) + "</div>" : "") +
      "<small>" + txt("Cor: velocidade do FLUXOS no instante da barra de tempo. Linhas brancas: o caminho da corrente. Rato sobre a água: velocidade, direção e profundidade.",
        "Colour: FLUXOS speed at the time on the time bar. White lines: where the current goes. Mouse over the water: speed, direction and depth.",
        "Color: velocidad de FLUXOS en el instante de la barra de tiempo. Líneas blancas: el camino de la corriente. Ratón sobre el agua: velocidad, dirección y profundidad.") + "</small>";
    this._vecShown = s;
  };

  // ---- location map (Diogo, 27 Dec 2026): always on, bottom left; the aerial photo around the eye with the eye as a
  // dot and what the view sees as a wedge, north up, a scale bar. It widens with the height of the view (300 m around
  // you at eye level, the whole area from high up). Clicking it moves there (the point looked at, or you at eye level).
  Realistic.prototype._mountMap = function () {
    var self = this, v = this.v, cv = document.createElement("canvas"), sz = MOBILE || innerWidth < 640 ? 118 : 172, dpr = Math.min(2, window.devicePixelRatio || 1);
    cv.id = "rv-map"; cv.width = cv.height = Math.round(sz * dpr);
    cv.style.cssText = "position:fixed;left:12px;bottom:52px;z-index:22;width:" + sz + "px;height:" + sz + "px;border-radius:6px;cursor:crosshair;" +
      "border:1px solid rgba(150,165,185,.55);box-shadow:0 2px 10px rgba(0,0,0,.45);background:#1a1f2b";
    cv.title = txt("Onde está: o ponto é a sua posição, a cunha o que está a ver. Clique para ir para lá.", "Where you are: the dot is your position, the wedge what you see. Click to go there.",
      "Dónde está: el punto es su posición, la cuña lo que ve. Haga clic para ir allí.");
    document.body.appendChild(cv);
    var img = new Image(), m = v.meta;
    img.onload = function () { self.mapImg = img; };
    // desktop: the photo the viewer has already downloaded (same address, from the cache); phones: the small copy (memory)
    img.src = (m.has_satellite ? (m.satellite_m && MOBILE ? "data/satellite_m.jpg" : "data/satellite.jpg") : "data/hillshade.png") + (v._v || "");
    cv.addEventListener("click", function (e) {
      var M = self._mapView; if (!M) return;
      var r = cv.getBoundingClientRect(), xm = M.cx + ((e.clientX - r.left) / r.width - .5) * M.win, zm = M.cz + ((e.clientY - r.top) / r.height - .5) * M.win;
      var SX = m.width * m.cellsize, SZ = m.height * m.cellsize; if (Math.abs(xm) > SX / 2 || Math.abs(zm) > SZ / 2) return;
      var c = v.camera, spanM = m.height * m.cellsize, wx = xm / spanM, wz = zm / spanM, gy = v.sampleTerrainAtWorld(wx, wz);
      if (c.ground) { if (!(v.insideBuilding && v.insideBuilding(wx, wz))) { c.ground.x = wx; c.ground.z = wz; c.ground.goal = null; } }
      else { c._anim = null; c.target = [wx, gy == null ? c.target[1] : gy, wz]; }
    });
    this.mapCv = cv; this.mapSz = sz;
  };
  // the forecast page around this view (same site): where its own panels lie over the view, in this view's pixels
  function hostRect(sel) {
    try {
      var fe = window.frameElement; if (!fe || !parent || parent === window) return null;
      var e = parent.document.querySelector(sel); if (!e || !e.offsetHeight || parent.getComputedStyle(e).display === "none" || parent.getComputedStyle(e).visibility === "hidden") return null;
      // in full screen (or the page's full-window fallback) only what is inside the 3-D view's box is drawn
      var pd = parent.document, wrap = fe.closest && fe.closest(".webglwrap"), fsE = pd.fullscreenElement || pd.webkitFullscreenElement;
      if ((fsE && !fsE.contains(e)) || (wrap && wrap.classList.contains("wg-fs") && !wrap.contains(e))) return null;
      var r = e.getBoundingClientRect(), f = fe.getBoundingClientRect();
      var o = { left: r.left - f.left, top: r.top - f.top, right: r.right - f.left, bottom: r.bottom - f.top };
      return o.right > 0 && o.bottom > 0 && o.left < f.width && o.top < f.height ? o : null;
    } catch (e) { return null; }
  }
  // Layout of everything drawn over the view (Diogo, 28 Dec 2026: "lots of stuff overlapping" in the page's 3-D view 4.1).
  // In the forecast page, its own controls are obstacles read from the page: "Lock view" and the animation controls (top
  // left), the clock and the full-screen button (top right), the 4.2 flood-depth map (bottom left), the mouse hint (bottom)
  // and, in full screen, the rain/flow/tide panel (right). This view then puts:
  //   top left, under "Lock view": the two tick boxes, the "illustrative view" note as a one-line chip (click to read it),
  //     and the legends, stopping above the 4.2 map;
  //   top right, under the clock and the full-screen button: the Streets panel, stopping above the location map;
  //   bottom right: the location map, above the mouse hint where they would meet.
  // Alone (not in the page): the tick boxes beside the Streets panel, the note at the top left, the map at the bottom left.
  var setS = function (e, k, v) { if (e && e.style[k] !== v) e.style[k] = v; };
  // the viewer's Streets panel is placed by stylesheets with !important: its place is set the same way
  var setI = function (e, k, v) { if (!e) return; var c = k.replace(/[A-Z]/g, function (x) { return "-" + x.toLowerCase(); }); if (e.style.getPropertyValue(c) !== v || e.style.getPropertyPriority(c) !== (v ? "important" : "")) { if (v) e.style.setProperty(c, v, "important"); else e.style.removeProperty(c); } };
  Realistic.prototype._layout = function () {
    var d = this.dock, row = this.dockRow, cv = this.mapCv, lb = this.lab, pn = document.getElementById("city-panel");
    if (!d || !row) return;
    var W = innerWidth, H = innerHeight, px = function (x) { return Math.round(x) + "px"; };
    var vb = hostRect(".viewctl .viewlock") || hostRect(".viewctl"), vt = hostRect(".viewctl .vc-toggle") || vb;
    if (vb) {
      var clock = hostRect(".clockbadge.wg"), fsb = hostRect(".wgfs"), ins = hostRect(".panel.inset"), hint = hostRect(".wg-hint"), side = hostRect(".fs-side");
      // the Streets panel stays at the far right; in full screen the page puts its rain/flow/tide panel to its left (wide
      // screens) or at the bottom right (narrower ones), never in the Streets panel's place (Diogo, 28 Dec 2026)
      var left = Math.max(8, Math.min(vt.left, vb.left)), rE = W - 12, sideLow = side && side.top > H * .4 && side.right > W - 320;
      var msz = cv ? cv.offsetHeight || this.mapSz : 0, insL = ins && ins.left < W / 2 && ins.bottom > H - 300;
      // the page's view options (sun, rain, show, view) may stand open: everything of ours goes below the whole block
      var vc = hostRect(".viewctl"), vB = Math.max(vb.bottom, vc ? vc.bottom : 0);
      if (W < 560) { this._layoutPhone({ left: vb.left, right: vb.right, top: vb.top, bottom: vB }, side, sideLow, fsb, clock, hint, msz); return; }
      setS(row, "flexWrap", ""); setS(row, "justifyContent", ""); setS(d, "maxWidth", ""); if (this.dockB) setS(this.dockB, "marginTop", ""); if (pn) setI(pn, "width", ""); if (cv) setS(cv, "display", "");
      // the location map: bottom left (bottom right while the page still shows its 4.2 map there), above the mouse hint
      // where they would meet
      var mL = insL ? rE - msz : left, mB = 12;
      if (hint && cv && hint.left < mL + msz + 4 && hint.right > mL - 4) mB = Math.max(mB, H - hint.top + 8);
      if (cv) { if (insL) { setS(cv, "left", "auto"); setS(cv, "right", px(W - rE)); } else { setS(cv, "left", px(left)); setS(cv, "right", "auto"); } setS(cv, "bottom", px(mB)); }
      // left column: tick boxes, note, legends; down to the 4.2 map or the location map
      var top = vB + 8, bot = insL ? ins.top - 8 : H - mB - msz - 10;
      var pl = pn && pn.offsetHeight ? pn.getBoundingClientRect().left : W, sl = side && !sideLow ? side.left : W;
      var two = left + Math.max(175, (document.getElementById("btn-vec") || {}).offsetWidth || 0, (document.getElementById("btn-imp") || {}).offsetWidth || 0, (document.getElementById("btn-str") || {}).offsetWidth || 0) + 240 < Math.min(pl, rE, sl) - 12;
      if (H < 520) two = false;
      setS(d, "top", px(top)); setS(d, "left", px(left)); setS(d, "right", "auto"); setS(d, "alignItems", "flex-start");
      setS(d, "flexDirection", two ? "row" : "column"); setS(d, "maxHeight", px(Math.max(80, bot - top))); setS(d, "overflowY", "auto");
      var shortF = H < 520;   // short frames (phones on their side): the tick boxes side by side, so the legends keep room
      d.classList.toggle("short", shortF);
      setS(row, "flexDirection", shortF ? "row" : "column"); setS(row, "alignItems", shortF ? "center" : "flex-start"); setS(row, "flexWrap", shortF ? "wrap" : "");
      setS(row, "maxWidth", shortF ? px(Math.min(pl, rE, sl) - 12 - left) : ""); setS(this.dockA, "maxWidth", "");
      if (lb && lb.parentNode !== this.dockA) { this._labCss = this._labCss || lb.style.cssText; this.dockA.appendChild(lb); lb.className = "rv-mini"; lb.style.cssText = ""; }
      if (lb) setS(lb, "maxWidth", two ? "170px" : "");
      // legends side by side (wrapping) in the room left of the Streets panel, so all show without scrolling
      if (this.dockB) {
        var aw = Math.max(175, this.dockA.offsetWidth || 0), room = Math.min(pl, rE, sl) - 12 - (left + aw + 8);
        if (side && sideLow) room = Math.min(room, side.left - 12 - (left + aw + 8));   // the page's charts low at the right: legends stay left of them
        if ((two && room >= 240) || shortF) { setS(this.dockB, "flexDirection", "row"); setS(this.dockB, "flexWrap", "wrap"); setS(this.dockB, "alignItems", "flex-start"); setS(this.dockB, "maxWidth", px(shortF ? Math.min(pl, rE, sl) - 12 - left : room)); }
        else { setS(this.dockB, "flexDirection", ""); setS(this.dockB, "flexWrap", ""); setS(this.dockB, "alignItems", ""); setS(this.dockB, "maxWidth", ""); }
        // the legends stand right of the location map: they may run down past its top, to the hint or the frame's foot,
        // as long as the tick boxes (left column) stay above the map
        if (two && cv && !insL) {
          var cbL = left + aw + 8, cbR = cbL + Math.max(240, room), b2 = H - 12;
          if (hint && hint.left < cbR && hint.right > cbL) b2 = Math.min(b2, hint.top - 8);
          if (side && side.left < cbL + 240 && side.right > cbL) b2 = Math.min(b2, side.top - 8);
          if (cbL > left + msz + 8 && top + (this.dockA.offsetHeight || 0) < bot && b2 > bot) setS(d, "maxHeight", px(b2 - top));
        }
      }
      // still too tall (narrow frames, one column): drop the legends' small explanatory notes rather than scroll
      d.classList.remove("compact"); if (d.scrollHeight > d.clientHeight + 2) d.classList.add("compact");
      // right column: the Streets panel, under the clock and the full-screen button, down to the map (if there) or the hint
      var tR = 12; if (clock && clock.right > rE - 260) tR = Math.max(tR, clock.bottom + 8); if (fsb && fsb.right > rE - 300) tR = Math.max(tR, fsb.bottom + 8);
      var bR = H - 12; if (insL && cv) bR = H - mB - msz - 10; if (hint && hint.right > rE - 300) bR = Math.min(bR, hint.top - 8);
      if (sideLow) bR = Math.min(bR, side.top - 8);
      if (vc && pn && vc.right > W - 12 - (pn.offsetWidth || 292) - 8) tR = Math.max(tR, vc.bottom + 8);   // never under the page's view options
      if (pn) { setI(pn, "top", px(tR)); setI(pn, "right", px(W - rE)); setI(pn, "maxHeight", px(Math.max(60, bR - tR))); setI(pn, "overflowY", "auto"); }
      return;
    }
    // alone
    if (lb && lb.parentNode === this.dockA) { document.body.appendChild(lb); lb.className = ""; lb.style.cssText = this._labCss || ""; lb.hidden = !this.on; }
    setS(d, "flexDirection", "");
    if (this.dockB) { setS(this.dockB, "flexDirection", ""); setS(this.dockB, "flexWrap", ""); setS(this.dockB, "alignItems", ""); setS(this.dockB, "maxWidth", ""); }
    if (pn) { setI(pn, "maxHeight", ""); setI(pn, "overflowY", ""); setI(pn, "top", ""); setI(pn, "right", ""); }
    setS(d, "left", ""); setS(d, "alignItems", ""); setS(d, "maxHeight", ""); setS(d, "overflowY", ""); setS(row, "flexDirection", ""); setS(row, "alignItems", "");
    if (cv) {   // bottom left, above the viewer's controls (the panel when open, else its "Controls" tab)
      var tab = document.getElementById("controls-tab"), panel = document.getElementById("controls");
      var el = tab && !tab.hidden ? tab : panel && panel.style.display !== "none" ? panel : null, tp = el ? el.getBoundingClientRect().top : H - 44;
      setS(cv, "left", "12px"); setS(cv, "right", "auto"); setS(cv, "bottom", px(Math.max(52, H - Math.min(tp, H - 44) + 8)));
    }
    var pr = pn && pn.offsetHeight > 0 && getComputedStyle(pn).display !== "none" ? pn.getBoundingClientRect() : null, rw = row.offsetWidth || 340;
    var lr = lb && !lb.hidden && lb.offsetHeight > 0 ? lb.getBoundingClientRect() : null, t, r;
    if (W < 560) {   // narrow window: tick boxes and legends under the Streets panel, map above the note at the bottom
      t = pr ? pr.bottom + 8 : 12; r = 12; setS(row, "flexWrap", "wrap"); setS(row, "justifyContent", "flex-end"); setS(d, "maxWidth", Math.round(W - 24) + "px");
      if (cv && lr && lr.top < H - 60) setS(cv, "bottom", px(Math.max(parseFloat(cv.style.bottom) || 0, H - lr.top + 8)));
    } else if (pr) {
      setS(row, "flexWrap", ""); setS(row, "justifyContent", ""); setS(d, "maxWidth", "");
      t = pr.top; r = W - pr.left + 8;
      if (lr && lr.bottom > t && W - r - rw < lr.right + 8) { t = Math.max(pr.top + Math.min(pr.height, 60), lr.bottom) + 8; r = 12; }
    } else { t = lr ? lr.bottom + 8 : 12; r = 12; }
    setS(d, "top", px(t)); setS(d, "right", px(r));
  };
  // phones (the page's 3-D view in full screen, or a narrow window): from the top, the two tick boxes side by side under the
  // controls button, the Streets panel across, the legends under it down to the page's rain/flow/tide panel, and the location
  // map above that panel at the bottom left when there is room for it (else hidden)
  Realistic.prototype._layoutPhone = function (vb, side, sideLow, fsb, clock, hint, msz) {
    var d = this.dock, row = this.dockRow, cv = this.mapCv, lb = this.lab, pn = document.getElementById("city-panel"), W = innerWidth, H = innerHeight;
    var px = function (x) { return Math.round(x) + "px"; };
    var top = Math.max(vb.bottom, fsb ? fsb.bottom : 0, clock ? clock.bottom : 0) + 8, low = sideLow ? side.top - 8 : (hint ? hint.top - 8 : H - 12);
    setS(d, "top", px(top)); setS(d, "left", "8px"); setS(d, "right", "auto"); setS(d, "alignItems", "flex-start"); setS(d, "flexDirection", "column");
    setS(row, "flexDirection", "row"); setS(row, "flexWrap", "wrap"); setS(row, "alignItems", "center"); setS(row, "justifyContent", "flex-start");
    d.classList.remove("short"); setS(d, "maxWidth", px(W - 16)); setS(row, "maxWidth", px(W - 16)); setS(this.dockA, "maxWidth", px(W - 16));
    if (this.dockB) { setS(this.dockB, "flexDirection", ""); setS(this.dockB, "flexWrap", ""); setS(this.dockB, "alignItems", ""); setS(this.dockB, "maxWidth", ""); }
    if (lb && lb.parentNode !== this.dockA) { this._labCss = this._labCss || lb.style.cssText; this.dockA.appendChild(lb); lb.className = "rv-mini"; lb.style.cssText = ""; }
    if (lb) setS(lb, "maxWidth", px(W - 24));
    var rb = row.getBoundingClientRect(), aB = this.dockA.getBoundingClientRect().bottom, pT = aB + 8, pH = 0;
    if (pn) { setI(pn, "top", px(pT)); setI(pn, "right", "8px"); setI(pn, "width", px(W - 16)); setI(pn, "maxHeight", px(Math.max(60, (low - pT) * .5))); setI(pn, "overflowY", "auto"); pH = pn.offsetHeight; }
    if (this.dockB) setS(this.dockB, "marginTop", px(pH + 8));
    setS(d, "maxHeight", px(Math.max(60, low - top))); setS(d, "overflowY", "auto");
    d.classList.remove("compact"); if (d.scrollHeight > d.clientHeight + 2) d.classList.add("compact");
    if (cv) {
      var db = d.getBoundingClientRect(), roomTop = Math.max(db.top + Math.min(d.scrollHeight, low - top), pT + pH) + 8;
      var mB = sideLow ? H - side.top + 8 : (hint ? H - hint.top + 8 : 12);
      var fits = H - mB - msz >= roomTop;
      setS(cv, "display", fits ? "" : "none"); setS(cv, "left", "8px"); setS(cv, "right", "auto"); setS(cv, "bottom", px(mB));
    }
  };
  Realistic.prototype._drawMap = function (U) {
    var cv = this.mapCv, img = this.mapImg, now = performance.now();
    if (!cv || now - (this._mapT || 0) < 90) return;
    this._mapT = now;
    var v = this.v, m = v.meta, c = v.camera;
    cv.hidden = !this.on;
    this._layout();
    if (!img || cv.hidden) return;
    var SX = m.width * m.cellsize, SZ = m.height * m.cellsize, spanM = SZ, ex = U.eyeM[0], ez = U.eyeM[2];
    var g = v.sampleTerrainAtWorld(ex / spanM, ez / spanM), gm = g == null ? m.z_min : g / U.ky + U.zmin, hag = Math.max(1.7, U.eyeM[1] - gm);
    var win = Math.max(300, Math.min(Math.max(SX, SZ) * 1.05, Math.max(hag * 5, c.ground ? 0 : c.distance * spanM * 1.4)));
    var cx = ex, cz = ez;
    this._mapView = { cx: cx, cz: cz, win: win };
    var ctx = cv.getContext("2d"), P = cv.width, k = P / win, iw = img.width, ih = img.height;
    ctx.fillStyle = "#1a1f2b"; ctx.fillRect(0, 0, P, P);
    // the photo: domain [-SX/2, SX/2] x [-SZ/2, SZ/2] metres, north (negative z) up
    var x0 = (cx - win / 2 + SX / 2) / SX * iw, y0 = (cz - win / 2 + SZ / 2) / SZ * ih, sw = win / SX * iw, sh = win / SZ * ih;
    var cx0 = Math.max(0, x0), cy0 = Math.max(0, y0), cx1 = Math.min(iw, x0 + sw), cy1 = Math.min(ih, y0 + sh);
    if (cx1 > cx0 && cy1 > cy0) ctx.drawImage(img, cx0, cy0, cx1 - cx0, cy1 - cy0, (cx0 - x0) / sw * P, (cy0 - y0) / sh * P, (cx1 - cx0) / sw * P, (cy1 - cy0) / sh * P);
    // the view: a wedge of the horizontal field of view, the eye as a dot
    var fw = U.fw, a = Math.atan2(fw[2], fw[0]), hf = Math.atan(Math.tan((c.fov || .9) / 2) * (cv.clientWidth ? innerWidth / Math.max(1, innerHeight) : 1.5)), r = P * .36, x = P / 2, y = P / 2;
    ctx.beginPath(); ctx.moveTo(x, y); ctx.arc(x, y, r, a - hf, a + hf); ctx.closePath();
    ctx.fillStyle = "rgba(255,214,102,.42)"; ctx.fill(); ctx.strokeStyle = "rgba(12,16,24,.8)"; ctx.lineWidth = Math.max(2, P / 70); ctx.stroke(); ctx.strokeStyle = "#ffd666"; ctx.lineWidth = Math.max(1, P / 150); ctx.stroke();
    ctx.beginPath(); ctx.arc(x, y, P * .035, 0, 6.2832); ctx.fillStyle = "#fff"; ctx.fill(); ctx.lineWidth = P / 90; ctx.strokeStyle = "#0c1018"; ctx.stroke();
    // north and a scale bar
    var fs = Math.round(P * .085);
    ctx.font = "600 " + fs + "px -apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif"; ctx.textAlign = "center"; ctx.textBaseline = "middle";
    ctx.fillStyle = "rgba(12,16,24,.75)"; ctx.beginPath(); ctx.arc(P - fs * .9, fs * .9, fs * .68, 0, 6.2832); ctx.fill();
    ctx.fillStyle = "#e6ebf2"; ctx.fillText("N", P - fs * .9, fs * .92);
    var nice = [25, 50, 100, 200, 250, 500, 1000, 2000], L = nice[0];
    for (var i = 0; i < nice.length; i++) if (nice[i] * k <= P * .38) L = nice[i];
    var bx = P * .06, by = P - P * .07, bl = L * k;
    ctx.fillStyle = "rgba(12,16,24,.72)"; ctx.fillRect(bx - P * .025, by - fs * 1.35, bl + P * .05, fs * 1.7);
    ctx.strokeStyle = "#e6ebf2"; ctx.lineWidth = Math.max(1.5, P / 110); ctx.beginPath(); ctx.moveTo(bx, by - P * .02); ctx.lineTo(bx, by); ctx.lineTo(bx + bl, by); ctx.lineTo(bx + bl, by - P * .02); ctx.stroke();
    ctx.fillStyle = "#e6ebf2"; ctx.font = "500 " + Math.round(fs * .85) + "px -apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif";
    ctx.fillText(L >= 1000 ? L / 1000 + " km" : L + " m", bx + bl / 2, by - fs * .7);
    if (this.vecOn && this.flowSpeedUp !== this._vecShown) this._vecUi();
  };
  // index buffer over the viewer's terrain vertices taking every k-th row and column
  // ground detail by distance (27 Dec 2026). The viewer's ground mesh is the full DEM everywhere (8 million triangles on
  // the 2 m grid) and it was drawn twice a frame, for the ground and for the water: most of each frame. Now the mesh is
  // cut into tiles of 64 cells; a tile near the eye keeps every cell, farther ones keep every 2nd, 4th, 8th or 16th
  // row and column. Tile edges always keep every vertex (the coarse cells along an edge are fanned to them), so
  // neighbouring tiles of different detail meet without gaps. Same vertex buffer as the viewer: only the indices change.
  Realistic.prototype._lod = function (eyeM) {
    var v = this.v, tm = v.terrainMesh, gl = v.gl, m = v.meta;
    if (!tm || !tm.meshW || !tm.useUint32 || typeof sampleHeight !== "function") return null;
    if (tm.meshW * tm.meshH < 600000) return null;   // a small mesh (the 20 m grid: 300 x 300) costs little whole
    var W = tm.meshW, H = tm.meshH, T = 64, L = this._lodS;
    if (!L || L.tm !== tm) {
      L = this._lodS = { tm: tm, nx: Math.ceil((W - 1) / T), ny: Math.ceil((H - 1) / T), cache: new Map(), lev: null, key: "",
        ok: new Uint8Array(W * H), buf: L && L.buf || gl.createBuffer(), n: 0 };
    }
    var SX = m.width * m.cellsize, SZ = m.height * m.cellsize;
    var key = Math.round(eyeM[0] / 25) + ":" + Math.round(eyeM[1] / 25) + ":" + Math.round(eyeM[2] / 25);
    if (key === L.key && L.n) return L;
    L.key = key;
    var f = MOBILE ? 260 : 420, dy = Math.max(0, eyeM[1] - (m.z_min + m.z_max) / 2), nT = L.nx * L.ny, lev = new Uint8Array(nT), tx, ty, same = !!L.lev;
    for (ty = 0; ty < L.ny; ty++) for (tx = 0; tx < L.nx; tx++) {
      var x0 = (tx * T / (W - 1) - .5) * SX, x1 = (Math.min(tx * T + T, W - 1) / (W - 1) - .5) * SX;
      var z0 = (ty * T / (H - 1) - .5) * SZ, z1 = (Math.min(ty * T + T, H - 1) / (H - 1) - .5) * SZ;
      var ddx = Math.max(x0 - eyeM[0], 0, eyeM[0] - x1), ddz = Math.max(z0 - eyeM[2], 0, eyeM[2] - z1), d = Math.sqrt(ddx * ddx + ddz * ddz + dy * dy);
      var k = d < f ? 1 : d < 2 * f ? 2 : d < 4 * f ? 4 : d < 8 * f ? 8 : 16, i = ty * L.nx + tx;
      lev[i] = k; if (same && L.lev[i] !== k) same = false;
    }
    if (same && L.n) return L;
    var self = this, parts = [], tot = 0;
    for (var i = 0; i < nT; i++) {
      var ck = lev[i] * 1e6 + i, a = L.cache.get(ck);
      if (!a) { a = self._lodTile(L, i % L.nx, Math.floor(i / L.nx), lev[i], W, H, T); L.cache.set(ck, a); }
      parts.push(a); tot += a.length;
    }
    var ix = new Uint32Array(tot), o = 0;
    for (i = 0; i < parts.length; i++) { ix.set(parts[i], o); o += parts[i].length; }
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, L.buf); gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, ix, gl.DYNAMIC_DRAW);
    L.n = tot; L.lev = lev;
    if (L.cache.size > 900) {                      // forget full-detail tiles that are not in use (about 100 kB each)
      L.cache.forEach(function (_, ck) { var j = ck % 1e6, k = Math.floor(ck / 1e6); if (k === 1 && lev[j] !== 1) L.cache.delete(ck); });
    }
    return L;
  };
  Realistic.prototype._lodTile = function (L, tx, ty, s, W, H, T) {
    var v = this.v, hd = v.heightData, mw = v.meta.width, mh = v.meta.height, ok = L.ok, out = [];
    var c0 = tx * T, c1 = Math.min(c0 + T, W - 1), r0 = ty * T, r1 = Math.min(r0 + T, H - 1);
    function id(r, c) { return r * W + c; }
    function good(i) {                              // same NoData rule as the viewer's mesh (no triangle on a missing cell)
      var q = ok[i];
      if (!q) { var r = Math.floor(i / W), c = i - r * W; var h = sampleHeight(hd, mw, mh, c / (W - 1), r / (H - 1)); q = ok[i] = h && h.valid !== false ? 1 : 2; }
      return q === 1;
    }
    function tri(a, b, c) { if (a !== b && b !== c && a !== c && good(a) && good(b) && good(c)) out.push(a, b, c); }
    function fine(ra, rb, ca, cb) {
      for (var r = ra; r < rb; r++) for (var c = ca; c < cb; c++) { var tl = id(r, c), tr = tl + 1, bl = tl + W, br = bl + 1; tri(tl, bl, tr); tri(tr, bl, br); }
    }
    s = Math.max(1, Math.min(s, c1 - c0, r1 - r0));
    if (s === 1) { fine(r0, r1, c0, c1); return new Uint32Array(out); }
    var cols = [], rows = [], c, r;
    for (c = c0; c < c1; c += s) cols.push(c); cols.push(c1);
    for (r = r0; r < r1; r += s) rows.push(r); rows.push(r1);
    for (var j = 0; j < rows.length - 1; j++) for (var i = 0; i < cols.length - 1; i++) {
      var ra = rows[j], rb = rows[j + 1], ca = cols[i], cb = cols[i + 1];
      var eT = j === 0, eB = j === rows.length - 2, eL = i === 0, eR = i === cols.length - 2;
      if (!(eT || eB || eL || eR)) { var tl = id(ra, ca), tr = id(ra, cb), bl = id(rb, ca), br = id(rb, cb); tri(tl, bl, tr); tri(tr, bl, br); continue; }
      // perimeter in the mesh's winding: down the left edge, along the bottom, up the right, back along the top
      var P = [], q, k = -1;
      if (eL) for (q = ra; q < rb; q++) P.push(id(q, ca)); else P.push(id(ra, ca));
      var iBL = P.length;
      if (eB) for (q = ca; q < cb; q++) P.push(id(rb, q)); else P.push(id(rb, ca));
      var iBR = P.length;
      if (eR) for (q = rb; q > ra; q--) P.push(id(q, cb)); else P.push(id(rb, cb));
      var iTR = P.length;
      if (eT) for (q = cb; q > ca; q--) P.push(id(ra, q)); else P.push(id(ra, cb));
      // fan from a corner whose two sides carry no extra vertices
      if (!eL && !eT) k = 0; else if (!eL && !eB) k = iBL; else if (!eB && !eR) k = iBR; else if (!eR && !eT) k = iTR;
      if (k < 0) { fine(ra, rb, ca, cb); continue; }
      for (var t = 1; t < P.length - 1; t++) tri(P[k], P[(k + t) % P.length], P[(k + t + 1) % P.length]);
    }
    return new Uint32Array(out);
  };
  Realistic.prototype._drawGround = function (U) {
    var v = this.v, gl = v.gl, L = this._lod(U.eyeM);
    if (L && L.n) { gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, L.buf); gl.drawElements(gl.TRIANGLES, L.n, gl.UNSIGNED_INT, 0); return; }
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, v.terrainIBO);
    gl.drawElements(gl.TRIANGLES, v.terrainMesh.nIndices, v.terrainMesh.useUint32 ? gl.UNSIGNED_INT : gl.UNSIGNED_SHORT, 0);
  };

  Realistic.prototype._coarse = function () {
    var v = this.v, tm = v.terrainMesh, gl = v.gl;
    if (!tm || !tm.meshW) return false;
    if (this._cm === tm) return true;
    var k = Math.max(1, Math.round(8 / ((v.meta.width - 1) / (tm.meshW - 1) * v.meta.cellsize))), W = tm.meshW, H = tm.meshH;
    var cols = [], rows = [], c, r;
    for (c = 0; c < W - 1; c += k) cols.push(c); cols.push(W - 1);
    for (r = 0; r < H - 1; r += k) rows.push(r); rows.push(H - 1);
    var big = W * H > 65535, ix = big ? new Uint32Array((cols.length - 1) * (rows.length - 1) * 6) : new Uint16Array((cols.length - 1) * (rows.length - 1) * 6), n = 0;
    for (r = 0; r < rows.length - 1; r++) for (c = 0; c < cols.length - 1; c++) {
      var tl = rows[r] * W + cols[c], tr = rows[r] * W + cols[c + 1], bl = rows[r + 1] * W + cols[c], br = rows[r + 1] * W + cols[c + 1];
      ix[n++] = tl; ix[n++] = bl; ix[n++] = tr; ix[n++] = tr; ix[n++] = bl; ix[n++] = br;
    }
    if (!this.cIBO) this.cIBO = gl.createBuffer();
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, this.cIBO); gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, ix, gl.STATIC_DRAW);
    this.cN = n; this.cType = big ? gl.UNSIGNED_INT : gl.UNSIGNED_SHORT; this._cm = tm;
    return true;
  };

  Realistic.prototype._cityTex = function (p, S) {
    var v = this.v, gl = v.gl, m = v.meta;
    gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, S.velTex); gl.uniform1i(p.u("uVel"), 0);
    gl.activeTexture(gl.TEXTURE1); gl.bindTexture(gl.TEXTURE_2D, S.velTexNext); gl.uniform1i(p.u("uVel2"), 1);
    gl.activeTexture(gl.TEXTURE2); gl.bindTexture(gl.TEXTURE_2D, v.heightmapTex); gl.uniform1i(p.u("uHm"), 2);
    gl.activeTexture(gl.TEXTURE3); gl.bindTexture(gl.TEXTURE_2D, this.signTex || v.heightmapTex); gl.uniform1i(p.u("uSign"), 3);
    this._bindOr(p, 4, true);
    var lay = v._draped && v._layerTex; gl.uniform1f(p.u("uHasLay"), lay ? 1 : 0);
    gl.activeTexture(gl.TEXTURE5); gl.bindTexture(gl.TEXTURE_2D, lay || v.heightmapTex); gl.uniform1i(p.u("uLay"), 5);
    gl.uniform1f(p.u("uFrac"), v.timeFrac || 0); gl.uniform1f(p.u("uHmax"), m.h_max || 0);
    gl.uniform1f(p.u("uZr"), m.z_max - m.z_min); gl.uniform1f(p.u("uZmin"), m.z_min);
    gl.uniform2f(p.u("uSpan"), m.width * m.cellsize, m.height * m.cellsize);
  };

  Realistic.prototype.render = function (S) {
    if (!this.on || !this.ready) return false;
    var v = this.v, gl = S.gl, m = v.meta, ext = this.inst, now = performance.now();
    if (!this._shore || this._shore.tm !== v.terrainMesh) this._smoothShore();
    var spanM = m.height * m.cellsize, m2w = 1 / spanM, ky = v.exaggeration / (m.z_max - m.z_min), zmin = m.z_min;
    var eyeW = S.eye, eyeM = [eyeW[0] / m2w, eyeW[1] / ky + zmin, eyeW[2] / m2w];
    var vm = v.camera.getViewMatrix(), fw = [-vm[2], -vm[6], -vm[10]], fl = Math.hypot(fw[0], fw[2]) || 1;
    fw = [fw[0] / fl, 0, fw[2] / fl];
    this._cull(eyeM, fw);
    var rain = Math.max(0, Math.min(1, v.rainAmount || 0));
    // weather at the forecast time (operational.js, from forcing.json): rain -> cloud, river flow -> muddy water
    var wx = v.forecastWeather || null, sm = function (a, b, x) { var t = Math.max(0, Math.min(1, (x - a) / (b - a))); return t * t * (3 - 2 * t); };
    var cloud = wx ? Math.max(.15, Math.min(1, .15 + wx.rain6 * .9 + wx.rain * .6)) : .6;
    var turb = wx ? sm(40, 400, wx.q) : .5;
    var U = { T: now / 1000, eyeM: eyeM, eyeW: eyeW, clip: -1e5, day: Math.max(0, Math.min(1, (S.sunDir[1] + .12) / .22)),
              storm: Math.max(cloud * .9 - .1, .65 * Math.min(1, rain * 1.6)), cloud: cloud, turb: turb, mvp: S.mvp, iv: S.invVP, m2w: m2w, ky: ky, zmin: zmin, mirror: false };
    U.day = U.day * U.day * (3 - 2 * U.day);
    U.fw = fw;
    // season for the trees: from the month of the forecast (the page's own date: forecasts are for the coming days)
    if (this._season == null) { var mo = new Date().getMonth(); this._season = [1, 1, .6, .25, 0, 0, 0, 0, 0, .25, .6, 1][mo]; }
    U.season = this._season;
    // the sun: "full daylight" (default) is a winter afternoon sun from the south-west, 30 degrees up; with the
    // page's local light conditions it follows the forecast hour (east in the morning, west in the evening,
    // never higher than the December sun at Alcacer). Its strength falls with the cloud of the forecast rain.
    var sd = S.sunDir, el, az;
    if (!v.sunFollowSim) { el = .52; az = .42; }
    else { el = Math.asin(Math.max(-1, Math.min(1, sd[1]))) * .36; az = Math.atan2(-sd[0], Math.max(sd[1], .05)); }
    U.sunL = [-Math.sin(az) * Math.cos(el), Math.sin(el), Math.cos(az) * Math.cos(el)];
    U.sunK = sm(-.02, .10, U.sunL[1]) * (1 - sm(.30, .85, cloud)) * U.day;
    U.rainNow = rain;
    U.wet = wx ? Math.min(1, wx.rain6 * .6 + wx.rain * .5) : 0;
    U.gust = Math.min(1, rain * .8 + (wx ? wx.rain6 * .3 : 0));
    // low mist over the valley in rain, and at dawn and dusk with the local light conditions on
    U.mist = Math.min(.7, .06 + .28 * Math.min(1, wx ? wx.rain6 : 0) + .30 * rain + (v.sunFollowSim ? .30 * (1 - sm(.04, .22, U.sunL[1])) * sm(-.12, 0, U.sunL[1]) : 0));
    var lvl = this._levelNear(S.velTex, eyeM), hasR = false;
    U.wl = lvl;
    // the mirror (a second drawing of the whole scene) fades out between 300 and 450 m above the water: from that high
    // the river shows little of the banks and the sky reflection is enough, and the high views are the slow ones
    var mirK = lvl === null ? 0 : Math.min(1, Math.max(0, (450 - (eyeM[1] - lvl)) / 150));
    U.mistZ = (lvl !== null ? lvl : m.z_min + 3) + 1;
    // water level fields of the two frames shown, and the sun's shadow maps
    U.lv = null;
    if (v.showWater && m.h_max > 0 && v.terrainMesh && v.terrainMesh.meshW) {
      var la = this._levelTex(S.velTex), lb = S.velTexNext && S.velTexNext !== S.velTex ? this._levelTex(S.velTexNext) : la;
      U.lv = Object.assign({ a: la, b: lb }, this.lvInfo);
    }
    U.nCars = this.traffic ? this._traffic(now, eyeM) : 0;
    U.nPeople = this.people ? this._walkers(now, eyeM) : 0;
    U.sm = this.quality >= 1 ? this._shadows(S, U, eyeM, fw) : null;
    var ge = sampleHeight(v.heightData, m.width, m.height, eyeM[0] / (m.width * m.cellsize) + .5, eyeM[2] / (m.height * m.cellsize) + .5);
    U.grass = this.quality >= 1 && ge && ge.valid !== false && eyeM[1] - (m.z_min + ge.z * (m.z_max - m.z_min)) < 45;
    // mirror of the town in the water near the eye
    if (lvl !== null && mirK > 0 && this.quality >= 2 && v.showWater && eyeM[1] > lvl + .2) {
      var rw = Math.max(64, S.cw >> 1), rh = Math.max(64, S.ch >> 1);
      this._reflTarget(rw, rh);
      var Lw = (lvl - zmin) * ky, Rm = new Float32Array([1, 0, 0, 0, 0, -1, 0, 0, 0, 0, 1, 0, 0, 2 * Lw, 0, 1]);
      var mvpR = Mat4.multiply(Mat4.create(), S.mvp, Rm), ivR = Mat4.create(); Mat4.invert(ivR, mvpR);
      var eW2 = [eyeW[0], 2 * Lw - eyeW[1], eyeW[2]];
      gl.bindFramebuffer(gl.FRAMEBUFFER, this.rFB); gl.viewport(0, 0, rw, rh);
      gl.clearColor(0, 0, 0, 1); gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
      this._scene(S, Object.assign({}, U, { mvp: mvpR, iv: ivR, eyeW: eW2, eyeM: [eyeM[0], 2 * lvl - eyeM[1], eyeM[2]], clip: lvl - .05, mirror: true }));
      hasR = true;
    }
    var film = this.P.ppC && this.quality >= 1 && this._filmTargets(S.cw, S.ch);
    gl.bindFramebuffer(gl.FRAMEBUFFER, film ? this.pp.fb : null); gl.viewport(0, 0, S.cw, S.ch);
    gl.clearColor(0, 0, 0, 1); gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    gl.disable(gl.BLEND);
    this._scene(S, U);
    // water (the viewer's own surface)
    if (v.showWater && m.h_max > 0) {
      var p = this.P.water, ls;
      this._common(p, U);
      gl.enable(gl.BLEND); gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA); gl.depthMask(false);
      gl.enable(gl.POLYGON_OFFSET_FILL); gl.polygonOffset(-1, -1);
      gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, S.velTex); gl.uniform1i(p.u("u_velocity"), 0);
      gl.activeTexture(gl.TEXTURE1); gl.bindTexture(gl.TEXTURE_2D, S.velTexNext); gl.uniform1i(p.u("u_velocity_next"), 1);
      gl.activeTexture(gl.TEXTURE2); gl.bindTexture(gl.TEXTURE_2D, this.hmS || v.heightmapTex); gl.uniform1i(p.u("u_heightmap"), 2);
      gl.activeTexture(gl.TEXTURE3); gl.bindTexture(gl.TEXTURE_2D, hasR ? this.rTex : v.heightmapTex); gl.uniform1i(p.u("uR"), 3);
      gl.uniform1f(p.u("u_time_frac"), v.timeFrac || 0); gl.uniform1f(p.u("u_h_max"), m.h_max);
      gl.uniform1f(p.u("u_z_range"), m.z_max - m.z_min); gl.uniform1f(p.u("u_exaggeration"), v.exaggeration);
      gl.uniform2f(p.u("u_texel_size"), 1 / m.width, 1 / m.height);
      gl.uniform2f(p.u("u_vel_range_x"), m.vx_min, m.vx_max); gl.uniform2f(p.u("u_vel_range_y"), m.vy_min, m.vy_max);
      gl.uniform2f(p.u("uRes"), S.cw, S.ch); gl.uniform1f(p.u("uHasR"), hasR ? mirK : 0); gl.uniform1f(p.u("uRain"), rain);
      if (!this._pierArr) {                        // piers in the river, for the wakes (meta.json "piers": x, z, radius)
        var pr = (this.meta && this.meta.piers) || [], pa = new Float32Array(48);
        pr.slice(0, 16).forEach(function (q, i) { pa[3 * i] = q[0]; pa[3 * i + 1] = q[1]; pa[3 * i + 2] = q[2]; });
        this._pierArr = pa; this._nPier = Math.min(16, pr.length);
      }
      gl.uniform3fv(p.u("uPier"), this._pierArr); gl.uniform1f(p.u("uNP"), this._nPier);
      gl.uniform2f(p.u("uSpanW"), m.width * m.cellsize, m.height * m.cellsize);
      gl.uniform1f(p.u("uSpd"), this.vecOn ? 1 : 0); gl.uniform1f(p.u("uSpdMax"), VEC_SPEED_MAX);
      this._bindLv(p, U);
      gl.bindBuffer(gl.ARRAY_BUFFER, v.terrainVBO);
      ls = [attr(gl, p, "a_position", 3, 20, 0, false, ext), attr(gl, p, "a_texcoord", 2, 20, 12, false, ext)];
      this._drawGround(U);
      off(gl, ls, ext);
      gl.disable(gl.POLYGON_OFFSET_FILL); gl.depthMask(true); gl.disable(gl.BLEND);
    }
    if (this.vecOn && m.h_max > 0) this._drawFlow(S, U);  // flow trails, on the water
    this._drawMap(U);
    if (this.imp) {                                // flooded buildings: the class tint and water line over their own faces
      gl.enable(gl.BLEND); gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA); gl.depthMask(false);
      gl.enable(gl.POLYGON_OFFSET_FILL); gl.polygonOffset(-1, -2);
      this._drawBld(S, U, 2);
      gl.disable(gl.POLYGON_OFFSET_FILL); gl.depthMask(true); gl.disable(gl.BLEND);
    }
    if (this.str) {                                // flooded streets: the class tint over the street surfaces, above the water
      gl.enable(gl.BLEND); gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA); gl.depthMask(false);
      gl.enable(gl.POLYGON_OFFSET_FILL); gl.polygonOffset(-1, -2);
      this._drawBld(S, U, 3);
      gl.disable(gl.POLYGON_OFFSET_FILL); gl.depthMask(true); gl.disable(gl.BLEND);
    }
    // falling rain, only when the forecast has rain
    if (rain > .01 && !this.imp) {
      var r = this.P.rain, a;
      this._common(r, U);
      gl.enable(gl.BLEND); gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA); gl.depthMask(false);
      gl.uniform3fv(r.u("uE"), eyeM); gl.uniform1f(r.u("uT0"), U.T % 1000); gl.uniform1f(r.u("uAsp"), S.cw / S.ch);
      gl.uniform1f(r.u("uSpanM"), spanM); gl.uniform3f(r.u("uVel"), 1.7, -9, .7);
      gl.bindBuffer(gl.ARRAY_BUFFER, this.rK); a = [attr(gl, r, "a_k", 1, 0, 0, false, ext)];
      gl.bindBuffer(gl.ARRAY_BUFFER, this.rI); a.push(attr(gl, r, "a_i", 1, 0, 0, true, ext));
      var boxes = [[[22, 16, 22], 3000, .62], [[60, 36, 60], 19000, .60]], k = this.quality === 0 ? .4 : 1;
      boxes.forEach(function (b) {
        gl.uniform3f(r.u("uBox"), b[0][0], b[0][1], b[0][2]); gl.uniform1f(r.u("uA"), b[2] * (.5 + .5 * rain));
        var n = Math.floor(b[1] * rain * k); if (n > 0) ext.drawArraysInstancedANGLE(gl.TRIANGLES, 0, 6, n);
      });
      off(gl, a, ext); gl.depthMask(true); gl.disable(gl.BLEND);
    }
    if (film) this._film(S, U);
    this._watch(now);
    return true;
  };

  Realistic.prototype._filmTargets = function (w, h) {
    var gl = this.v.gl, pp = this.pp;
    if (pp && pp.w === w && pp.h === h) return true;
    if (pp) { [pp.tex, pp.b1, pp.b2, pp.dt, pp.ao].forEach(function (t) { if (t) gl.deleteTexture(t); }); if (pp.rb) gl.deleteRenderbuffer(pp.rb); [pp.fb, pp.f1, pp.f2, pp.fa].forEach(function (f) { if (f) gl.deleteFramebuffer(f); }); }
    var bw = Math.max(16, w >> 2), bh = Math.max(16, h >> 2);
    pp = this.pp = { w: w, h: h, bw: bw, bh: bh, tex: newTex(gl, w, h, gl.LINEAR), b1: newTex(gl, bw, bh, gl.LINEAR), b2: newTex(gl, bw, bh, gl.LINEAR) };
    pp.fb = gl.createFramebuffer(); gl.bindFramebuffer(gl.FRAMEBUFFER, pp.fb);
    gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, pp.tex, 0);
    var ok = false;
    if (this.depthTexExt && this.P.ppAO) {           // depth as a texture: the ambient occlusion reads it
      pp.dt = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, pp.dt);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.DEPTH_COMPONENT, w, h, 0, gl.DEPTH_COMPONENT, gl.UNSIGNED_INT, null);
      [gl.TEXTURE_MIN_FILTER, gl.TEXTURE_MAG_FILTER].forEach(function (k) { gl.texParameteri(gl.TEXTURE_2D, k, gl.NEAREST); });
      [gl.TEXTURE_WRAP_S, gl.TEXTURE_WRAP_T].forEach(function (k) { gl.texParameteri(gl.TEXTURE_2D, k, gl.CLAMP_TO_EDGE); });
      gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.DEPTH_ATTACHMENT, gl.TEXTURE_2D, pp.dt, 0);
      ok = gl.checkFramebufferStatus(gl.FRAMEBUFFER) === gl.FRAMEBUFFER_COMPLETE;
      if (!ok) { gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.DEPTH_ATTACHMENT, gl.TEXTURE_2D, null, 0); gl.deleteTexture(pp.dt); pp.dt = null; }
      else {
        pp.aw = Math.max(16, w >> 1); pp.ah = Math.max(16, h >> 1); pp.ao = newTex(gl, pp.aw, pp.ah, gl.LINEAR);
        pp.fa = gl.createFramebuffer(); gl.bindFramebuffer(gl.FRAMEBUFFER, pp.fa); gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, pp.ao, 0);
        gl.bindFramebuffer(gl.FRAMEBUFFER, pp.fb);
      }
    }
    if (!ok) {
      pp.rb = gl.createRenderbuffer(); gl.bindRenderbuffer(gl.RENDERBUFFER, pp.rb); gl.renderbufferStorage(gl.RENDERBUFFER, gl.DEPTH_COMPONENT16, w, h);
      gl.framebufferRenderbuffer(gl.FRAMEBUFFER, gl.DEPTH_ATTACHMENT, gl.RENDERBUFFER, pp.rb);
      ok = gl.checkFramebufferStatus(gl.FRAMEBUFFER) === gl.FRAMEBUFFER_COMPLETE;
    }
    pp.f1 = gl.createFramebuffer(); gl.bindFramebuffer(gl.FRAMEBUFFER, pp.f1); gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, pp.b1, 0);
    pp.f2 = gl.createFramebuffer(); gl.bindFramebuffer(gl.FRAMEBUFFER, pp.f2); gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, pp.b2, 0);
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    if (!ok) { this.P.ppC = null; return false; }
    return true;
  };
  Realistic.prototype._film = function (S, U) {
    var gl = this.v.gl, pp = this.pp, ext = this.inst, self = this;
    gl.disable(gl.DEPTH_TEST); gl.disable(gl.BLEND);
    function pass(p, fb, w, h, tex, set) {
      gl.bindFramebuffer(gl.FRAMEBUFFER, fb); gl.viewport(0, 0, w, h); gl.useProgram(p);
      gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, tex); gl.uniform1i(p.u("uS"), 0);
      set(p);
      gl.bindBuffer(gl.ARRAY_BUFFER, self.quadBuf); var l = [attr(gl, p, "a_pos", 2, 0, 0, false, ext)];
      gl.drawArrays(gl.TRIANGLES, 0, 6); off(gl, l, ext);
    }
    pass(this.P.ppB, pp.f1, pp.bw, pp.bh, pp.tex, function (p) { gl.uniform2f(p.u("uPx"), 1 / pp.w, 1 / pp.h); });
    pass(this.P.ppBl, pp.f2, pp.bw, pp.bh, pp.b1, function (p) { gl.uniform2f(p.u("uD"), 1 / pp.bw, 0); });
    pass(this.P.ppBl, pp.f1, pp.bw, pp.bh, pp.b2, function (p) { gl.uniform2f(p.u("uD"), 0, 1 / pp.bh); });
    var cam = this.v.camera;
    if (pp.dt) pass(this.P.ppAO, pp.fa, pp.aw, pp.ah, pp.dt, function (p) {
      gl.uniform2f(p.u("uPx"), 1 / pp.aw, 1 / pp.ah); gl.uniform1f(p.u("uN"), cam.near); gl.uniform1f(p.u("uF"), cam.far);
      gl.uniform1f(p.u("uFoc"), pp.ah * .5 / Math.tan((cam.fov || .785) / 2)); gl.uniform1f(p.u("uR"), 1.6 * U.m2w);   // 1.6 m
    });
    pass(this.P.ppC, null, S.cw, S.ch, pp.tex, function (p) {
      gl.activeTexture(gl.TEXTURE1); gl.bindTexture(gl.TEXTURE_2D, pp.b1); gl.uniform1i(p.u("uB"), 1);
      gl.activeTexture(gl.TEXTURE2); gl.bindTexture(gl.TEXTURE_2D, pp.ao || pp.b1); gl.uniform1i(p.u("uAO"), 2); gl.uniform1f(p.u("uHasAO"), pp.ao ? 1 : 0);
      gl.uniform2f(p.u("uPx"), 1 / pp.w, 1 / pp.h); gl.uniform1f(p.u("uT"), U.T);
      gl.uniform1f(p.u("uDay"), U.day); gl.uniform1f(p.u("uSunK"), U.sunK); gl.uniform1f(p.u("uStorm"), U.storm);
    });
    gl.enable(gl.DEPTH_TEST);
  };

  // too slow: drop the mirror, then the shadows and film, then switch off. Median frame time over ~3 s windows; loading stalls
  // (a frame over 0.4 s: scene files, a new flood frame, a jump to eye level) start the window again.
  Realistic.prototype._watch = function (now) {
    if (this._noWatch) return;
    var dt = this._lastT ? now - this._lastT : 0;
    this._lastT = now;
    if (document.hidden || dt > 400) { this._fps = []; this._t0 = now; return; }
    if (dt) this._fps.push(dt);
    if (now - this._t0 < 3000 || this._fps.length < 30) return;
    var a = this._fps.slice().sort(function (x, y) { return x - y; }), ms = a[a.length >> 1];
    this._fps = []; this._t0 = now;
    // step down before giving up (27 Dec 2026: the flyover's high views tripped the switch-off on ordinary laptops,
    // leaving the plain view): full -> no mirror -> phone level (no shadows, film or grass); off only if still very slow
    if (ms > 55 && this._step < LADDER.length - 1) { this._step++; this._applyStep(); this._strikes = 0; this._fast = 0; return; }
    // and back up when frames are quick again for ~10 s (the flyover's low passes cost much less than its high views)
    this._fast = ms < 26 ? (this._fast || 0) + 1 : 0;
    if (this._fast >= 3 && this._step > 0) { this._step--; this._applyStep(); this._fast = 0; }
    this._strikes = ms > 120 ? (this._strikes || 0) + 1 : 0;
    if (this._strikes >= 2) {
      this._strikes = 0; this.setOn(false);
      this.toast(txt("Vista realista desligada: este aparelho é lento demais. A mostrar a vista simples.", "Realistic view switched off: this device is too slow. Showing the plain view.", "Vista realista desactivada: este dispositivo es demasiado lento. Se muestra la vista simple."));
    }
  };

  // ------------------------------------------------------------------ interface
  Realistic.prototype.toast = function (s) {
    var t = document.createElement("div");
    t.textContent = s;
    t.style.cssText = "position:fixed;left:50%;top:60px;transform:translateX(-50%);z-index:40;background:rgba(5,8,20,.88);color:#e8eef7;" +
      "padding:8px 14px;border-radius:8px;font:13px/1.35 -apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;max-width:80vw";
    document.body.appendChild(t); setTimeout(function () { t.remove(); }, 6000);
  };
  Realistic.prototype.label = function () {
    var h = (this.meta && this.meta.heights) || {}, lidar = (h.lidar || 0) > (h.estimated || 0);
    return txt(
      "Vista ilustrativa: edifícios" + (lidar ? "" : " (alturas estimadas)") + ", fachadas, lojas, ruas, monumentos, pontes e árvores são desenhados a partir de fotografias e do OpenStreetMap, não medidos. A profundidade e a extensão da água vêm da previsão.",
      "Illustrative view: buildings" + (lidar ? "" : " (estimated heights)") + ", house fronts, shops, streets, monuments, bridges and trees are drawn from photographs and OpenStreetMap, not measured. Water depth and extent come from the forecast.",
      "Vista ilustrativa: edificios" + (lidar ? "" : " (alturas estimadas)") + ", fachadas, tiendas, calles, monumentos, puentes y árboles están dibujados a partir de fotografías y OpenStreetMap, no medidos. La profundidad y la extensión del agua vienen de la previsión.");
  };
  Realistic.prototype.ui = function () {
    var b = this.btn, l = this.lab;
    if (b) {
      b.classList.toggle("active", this.on);
      b.setAttribute("aria-pressed", this.on ? "true" : "false");
      b.textContent = this.loading ? txt("A carregar…", "Loading…", "Cargando…") : "🏘 " + txt("Vista realista", "Realistic view", "Vista realista");
    }
    if (l) { l.hidden = !this.on; l.textContent = this.label(); }
    if (this.impBtn) this._impUi();
    if (this.vecBtn) this._vecUi();
  };
  Realistic.prototype.mount = function () {
    var self = this, b = document.createElement("button"), l = document.createElement("div");
    b.id = "btn-real"; b.type = "button";
    b.title = txt("Vista realista (teste): casas, telhados e árvores desenhados sobre a previsão", "Realistic view (test): drawn houses, roofs and trees over the forecast", "Vista realista (prueba)");
    b.style.cssText = "position:fixed;right:12px;top:12px;z-index:23;padding:7px 12px;border-radius:8px;cursor:pointer;" +
      "font:600 13px -apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;color:#e8eef7;background:rgba(5,8,20,.78);" +
      "border:1px solid rgba(120,160,220,.45)";
    var st = document.createElement("style");
    st.textContent = "#btn-real.active{background:#c98a00!important;color:#111!important;border-color:#c98a00!important}" +
      "@media (max-width:640px){#real-label{top:118px!important;left:8px!important;right:8px!important;max-width:none!important;font-size:11px!important}}";
    document.head.appendChild(st);
    b.addEventListener("click", function () { self.toggle(); });
    l.id = "real-label"; l.hidden = true;
    l.style.cssText = "position:fixed;left:12px;top:12px;z-index:21;max-width:min(520px,calc(100vw - 200px));text-align:left;" +
      "background:rgba(5,8,20,.80);color:#f1e3b8;padding:6px 12px;border-radius:8px;pointer-events:none;" +
      "font:12px/1.35 -apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;border:1px solid rgba(201,138,0,.55)";
    document.body.appendChild(l);              // no switch: the realistic view is the 3-D view
    l.addEventListener("click", function () { if (l.classList.contains("rv-mini")) l.classList.toggle("open"); });
    this.lab = l; this.ui();
    this._mountImp();
    this._mountVec();
    this._mountProbe();
    this._mountMap();
    window.addEventListener("hashchange", function () { lang = (location.hash.match(/lang=(pt|en|es)/) || [0, lang])[1]; self.ui(); });
  };

  // Flooded-buildings analysis (Diogo, 27 Dec 2026): a button that turns every building into a see-through shell with
  // dark edges, coloured by the water next to it at the time shown (classes of the 2-D Buildings layer), with the
  // water line on the facades; trees, cars and people are hidden so nothing stands in the way.
  // Flooded-buildings analysis: a tick box like "Corrente"; every building keeps its 3-D look, gets its outline and a
  // see-through cover, blue without water next to its walls, red and blinking with 10 cm or more (Diogo, 28 Dec 2026)
  Realistic.prototype._mountImp = function () {
    var self = this, b = document.createElement("label"), g = document.createElement("div");
    b.id = "btn-imp";
    var st = document.createElement("style");
    st.textContent = "#btn-imp{position:fixed;right:12px;bottom:14px;z-index:23;padding:6px 11px;border-radius:6px;cursor:pointer;user-select:none;" +
      "font:600 12px/1.2 -apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;color:#e6ebf2;background:rgba(12,16,24,.86);" +
      "border:1px solid rgba(150,165,185,.45);display:flex;align-items:center;gap:7px}" +
      "#btn-imp input{margin:0;width:14px;height:14px;accent-color:#e0142a;cursor:pointer}" +
      "#imp-leg{position:fixed;right:12px;bottom:52px;z-index:23;background:rgba(12,16,24,.90);color:#e6ebf2;padding:8px 11px;border-radius:6px;" +
      "font:12px/1.4 -apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;border:1px solid rgba(150,165,185,.35);width:230px;box-sizing:border-box}" +
      "#imp-leg b{font-weight:600;display:block;margin-bottom:4px}#imp-leg .r{display:flex;align-items:center;gap:7px;margin:2px 0}" +
      "#imp-leg i{display:inline-block;flex:0 0 16px;height:10px;border:1px solid #c9d2de}#imp-leg small{display:block;margin-top:5px;color:#aab4c2;font-size:11px}" +
      "#imp-leg i.bk{animation:rvblink .63s ease-in-out infinite alternate}@keyframes rvblink{from{opacity:.35}to{opacity:1}}" +
      "@media (max-width:640px){#imp-leg{width:200px;font-size:11px;padding:6px 9px}#imp-leg small{font-size:10px}}" +
      // both tick buttons: large, high-contrast, clearly lit when on (operational tool, read at a glance)
      "#btn-vec,#btn-imp,#btn-str{padding:9px 14px 9px 12px!important;font:700 14px/1.2 -apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif!important;color:#fff!important;" +
      "background:rgba(10,14,22,.92)!important;border:1.5px solid rgba(190,205,225,.75)!important;border-radius:8px!important;gap:10px!important;" +
      "box-shadow:0 2px 10px rgba(0,0,0,.45);transition:background .15s,border-color .15s}" +
      "#btn-vec:hover,#btn-imp:hover,#btn-str:hover{border-color:#fff!important;background:rgba(28,36,52,.95)!important}" +
      "#btn-vec input,#btn-imp input,#btn-str input{width:19px!important;height:19px!important}" +
      "@media (min-width:641px){#btn-vec,#btn-imp,#btn-str{min-width:196px;box-sizing:border-box}}" +
      "#btn-vec:has(input:checked){background:rgba(14,74,110,.95)!important;border-color:#5ec4ff!important}" +
      "#btn-imp:has(input:checked){background:rgba(110,16,26,.95)!important;border-color:#ff5a6a!important}" +
      "#btn-str:has(input:checked){background:rgba(112,62,0,.95)!important;border-color:#ffb23e!important}" +
      "#btn-str{display:flex;align-items:center;cursor:pointer;user-select:none}#btn-str input{margin:0;accent-color:#e07800;cursor:pointer}#str-leg{background:rgba(12,16,24,.90);color:#e6ebf2;padding:8px 11px;border-radius:6px;" +
      "font:12px/1.4 -apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;border:1px solid rgba(150,165,185,.35);width:230px;box-sizing:border-box}" +
      "#str-leg b{font-weight:600;display:block;margin-bottom:4px}#str-leg .r{display:flex;align-items:center;gap:7px;margin:2px 0}" +
      "#str-leg i{display:inline-block;flex:0 0 16px;height:10px;border:1px solid #c9d2de}#str-leg small{display:block;margin-top:5px;color:#aab4c2;font-size:11px}" +
      "#str-leg i.bk{animation:rvblink .63s ease-in-out infinite alternate}@media (max-width:640px){#str-leg{width:200px;font-size:11px;padding:6px 9px}#str-leg small{font-size:10px}}" +
      "@media (max-width:640px){#btn-vec,#btn-imp,#btn-str{padding:8px 11px 8px 10px!important;font-size:13px!important;gap:8px!important}#btn-vec input,#btn-imp input,#btn-str input{width:17px!important;height:17px!important}}";
    document.head.appendChild(st);
    b.innerHTML = '<input type="checkbox"><span></span>';
    var ck = b.querySelector("input");
    ck.addEventListener("change", function () { self.setImp(ck.checked); });
    g.id = "imp-leg"; g.hidden = true;
    document.body.appendChild(b); document.body.appendChild(g);
    this.impBtn = b; this.impCk = ck; this.impLeg = g;
    var sb = document.createElement("label"), sg = document.createElement("div");
    sb.id = "btn-str"; sb.innerHTML = '<input type="checkbox"><span></span>'; sg.id = "str-leg"; sg.hidden = true;
    var sk = sb.querySelector("input");
    sk.addEventListener("change", function () { self.setStr(sk.checked); });
    document.body.appendChild(sb); document.body.appendChild(sg);
    this.strBtn = sb; this.strCk = sk; this.strLeg = sg; this._impUi();
    window.addEventListener("hashchange", function () { self._impUi(); });
  };
  Realistic.prototype.setStr = function (on) {
    this.str = !!on; this._impUi();
    if (this.v && this.v.requestRender) try { this.v.requestRender(); } catch (e) {}
  };
  Realistic.prototype.setImp = function (on) {
    this.imp = !!on; this._impUi();
    if (this.v && this.v.requestRender) try { this.v.requestRender(); } catch (e) {}
  };
  Realistic.prototype._impUi = function () {
    var b = this.impBtn, g = this.impLeg; if (!b) return;
    b.hidden = !this.on;
    if (this.impCk) this.impCk.checked = !!this.imp;
    b.querySelector("span").textContent = txt("Edifícios inundados", "Flooded buildings", "Edificios inundados");
    b.title = txt("Contorno de todos os edifícios, cor pela água junto às fachadas no instante mostrado: azul sem água; amarelo, laranja e vermelho (acima de 1 m) a piscar",
      "Outline of every building, coloured by the water next to its walls at the time shown: blue dry; yellow, orange and red (over 1 m) blinking",
      "Contorno de todos los edificios, color por el agua junto a las fachadas en el instante mostrado: azul sin agua; amarillo, naranja y rojo (más de 1 m) intermitentes");
    g.hidden = !(this.on && this.imp);
    var both = !!(this.str && this.strBtn);   // both analyses on: one legend for the two (same classes and colours)
    g.innerHTML = "<b>" + (both ? txt("Edifícios e ruas: água", "Buildings and streets: water", "Edificios y calles: agua")
                               : txt("Edifícios e água junto às fachadas", "Buildings and water next to the walls", "Edificios y agua junto a las fachadas")) + "</b>" +
      '<div class="r"><i style="background:rgba(41,107,219,.55)"></i>' + txt("sem água (< 0,1 m)", "dry (< 0.1 m)", "sin agua (< 0,1 m)") + "</div>" +
      '<div class="r"><i class="bk" style="background:#ffdb29"></i>0,1–0,5 m</div>'.replace(/,/g, lang === "en" ? "." : ",") +
      '<div class="r"><i class="bk" style="background:#ff8500"></i>0,5–1 m</div>'.replace(/,/g, lang === "en" ? "." : ",") +
      '<div class="r"><i class="bk" style="background:#eb141f"></i>' + txt("mais de 1 m", "over 1 m", "más de 1 m") + "</div>" +
      '<div class="r" style="color:#aab4c2;font-size:11px">' + txt("as cores com água piscam", "the colours with water blink", "los colores con agua parpadean") + "</div>" +
      '<div class="r"><i style="background:#fff;height:2px;border:0"></i>' + txt("nível da água na fachada", "water level on the wall", "nivel del agua en la fachada") + "</div>" +
      "<small>" + (both ? txt("Junto às fachadas e sobre as ruas (FLUXOS), no instante da barra de tempo. Árvores e carros ocultos.",
                              "Next to the walls and on the streets (FLUXOS), at the time on the time bar. Trees and cars hidden.",
                              "Junto a las fachadas y sobre las calles (FLUXOS), en el instante de la barra de tiempo. Árboles y coches ocultos.")
                    : txt("Instante da barra de tempo. Árvores e carros ocultos.", "At the time on the time bar. Trees and cars hidden.", "En el instante de la barra de tiempo. Árboles y coches ocultos.")) + "</small>";
    var sb = this.strBtn, sg = this.strLeg; if (!sb) return;
    sb.hidden = !this.on; if (this.strCk) this.strCk.checked = !!this.str;
    sb.querySelector("span").textContent = txt("Ruas inundadas", "Flooded streets", "Calles inundadas");
    sb.title = txt("Ruas e passeios coloridos pela água sobre eles no instante mostrado: azul sem água; amarelo, laranja e vermelho (acima de 1 m) a piscar",
      "Streets and pavements coloured by the water on them at the time shown: blue dry; yellow, orange and red (over 1 m) blinking",
      "Calles y aceras coloreadas por el agua sobre ellas en el instante mostrado: azul sin agua; amarillo, naranja y rojo (más de 1 m) intermitentes");
    sg.hidden = !(this.on && this.str) || (this.on && this.imp);   // with Flooded buildings on, its legend covers both
    var cm = function (t) { return t.replace(/,/g, lang === "en" ? "." : ","); };
    sg.innerHTML = "<b>" + txt("Ruas e água à superfície", "Streets and water on them", "Calles y agua en superficie") + "</b>" +
      '<div class="r"><i style="background:rgba(41,107,219,.55)"></i>' + txt("sem água (< 0,1 m)", "dry (< 0.1 m)", "sin agua (< 0,1 m)") + "</div>" +
      cm('<div class="r"><i class="bk" style="background:#ffdb29"></i>0,1–0,5 m</div>') +
      cm('<div class="r"><i class="bk" style="background:#ff8500"></i>0,5–1 m</div>') +
      '<div class="r"><i class="bk" style="background:#eb141f"></i>' + txt("mais de 1 m", "over 1 m", "más de 1 m") + "</div>" +
      '<div class="r" style="color:#aab4c2;font-size:11px">' + txt("as cores com água piscam", "the colours with water blink", "los colores con agua parpadean") + "</div>" +
      "<small>" + txt("Profundidade do FLUXOS no instante da barra de tempo.", "FLUXOS depth at the time on the time bar.", "Profundidad de FLUXOS en el instante de la barra de tiempo.") + "</small>";
  };

  function start() {
    if (typeof viewer === "undefined" || !viewer || !viewer.meta || !viewer.gl) { setTimeout(start, 400); return; }
    // realistic/index.json lists one scene per model grid (2 m, 20 m); take the one built for this viewer's grid
    fetch(BASE + "index.json", { cache: "no-cache" }).then(function (r) { return r.ok ? r.json() : null; }).then(function (ix) {
      var sc = ((ix && ix.scenes) || []).filter(function (s) { return sameGrid(s.grid, viewer.meta); })[0];
      if (!sc) return;                             // no scene for this site or this grid: plain view
      var R = new Realistic(viewer);
      R.base = BASE + sc.dir + "/";
      viewer.realistic = R;
      viewer.realisticHook = function (S) { try { return R.render(S); } catch (e) { console.error(e); R.setOn(false); return false; } };
      R.mount();
      R.toggle();                                  // the 3-D view is the realistic one; the plain view only as fallback
    }).catch(function () {});
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start); else start();
})();
