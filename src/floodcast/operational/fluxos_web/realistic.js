/* Floodcast "Realistic view" for the FLUXOS WebGL viewer (floodcast-owned).
 *
 * Loads by itself (since 22 Dec 2026 it is the 3-D view; the plain viewer only remains as the fallback for
 * browsers without the WebGL extensions it needs and for devices too slow for it). It draws the scene itself (index.html's render() calls
 * viewer.realisticHook once the camera is known): overcast sky and haze, the terrain picture graded for a
 * grey day, OpenStreetMap buildings with drawn house fronts and tiled roofs, trees where the satellite
 * picture shows them, the forecast water with a mirror of the town, mud colour and rain rings, and
 * falling rain when the forecast has rain. The water depth and extent are the forecast's; everything
 * else is drawn, which a label on screen says the whole time.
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
  var COMMON = [
    "const float PI=3.14159265;",
    "uniform float uT; uniform vec3 uEye; uniform float uClip; uniform float uDay; uniform float uStorm; uniform float uCloud; uniform float uTurb;",
    "float h1(vec2 p){vec3 q=fract(vec3(p.xyx)*.1031);q+=dot(q,q.yzx+33.33);return fract((q.x+q.y)*q.z);}",
    "vec2 h2(vec2 p){vec3 q=fract(vec3(p.xyx)*vec3(.1031,.1030,.0973));q+=dot(q,q.yzx+33.33);return fract((q.xx+q.yz)*q.zy);}",
    "float vn(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(h1(i),h1(i+vec2(1,0)),f.x),mix(h1(i+vec2(0,1)),h1(i+vec2(1,1)),f.x),f.y);}",
    "float fbm(vec2 p){float a=.5,s=0.;for(int i=0;i<5;i++){s+=a*vn(p);p=mat2(1.6,1.2,-1.2,1.6)*p;a*=.5;}return s;}",
    // sky: fair (blue with scattered cloud, as on the town webcam on a dry day) to overcast, by uCloud (forecast rain)
    "vec3 sky(vec3 d){float y=max(d.y,0.);vec3 c=mix(vec3(.36,.395,.425),vec3(.13,.15,.18),smoothstep(0.,.42,y));",
    " vec2 q=d.xz/(y+.16);float n=fbm(q*1.1+vec2(uT*.012,0.)),m=fbm(q*2.7+n*2.+vec2(uT*.02,3.));",
    " float k=smoothstep(.015,.13,y);c*=mix(1.,.30+1.35*mix(n,m,.45),k*(.55+.45*uStorm));",
    " vec3 fc=mix(vec3(.40,.50,.53),vec3(.12,.25,.46),smoothstep(0.,.55,y));float cm=smoothstep(.60-.30*uCloud,.78-.25*uCloud,mix(n,m,.45))*k;",
    " fc=mix(fc,vec3(.62,.63,.64)*(.75+.35*n),cm*.9);c=mix(fc,c,smoothstep(.40,.85,uCloud));",
    " c+=vec3(.10,.105,.10)*pow(max(dot(normalize(vec3(d.x,.0,d.z)),normalize(vec3(-.8,0.,.35))),0.),3.)*(1.-smoothstep(0.,.5,y));",
    " return c*(1.15-.15*uStorm);}",
    "vec3 haze(vec3 c,vec3 w){vec3 v=w-uEye;float d=length(v);v/=max(d,1e-3);float f=(1.-exp(-pow(d*(.00028+.00030*uStorm),1.35)))*.97;",
    " f*=mix(1.,.12,smoothstep(.04,.45,-v.y));",   // looking down from above: through less air
    " vec3 s=sky(normalize(vec3(v.x,max(v.y,.015),v.z)));return mix(c,s,f);}",
    "vec3 amb(vec3 n){return mix(vec3(.30,.29,.27),vec3(1.02,1.07,1.13),n.y*.5+.5)*(1.+.16*dot(n,normalize(vec3(-.8,.2,.35))));}",
    "vec3 outc(vec3 c){c*=.62*mix(.10,1.,uDay);c=c*(2.51*c+.03)/(c*(2.43*c+.59)+.14);float l=dot(c,vec3(.3,.59,.11));",
    " c=mix(vec3(l),c,.84);c=mix(c,c*vec3(.75,.85,1.15),(1.-uDay)*.6);return pow(clamp(c,0.,1.),vec3(1./2.2));}",
    "vec3 lin(vec3 c){return c*c*(.3+.7*c);}",
    ""].join("\n");
  // metres <-> viewer world: X,Z metres from the grid centre; Y metres of elevation (heightmap datum)
  var TOWORLD = "uniform mat4 u_mvp; uniform float u_m2w, u_ky, u_zmin;\n" +
    "vec4 proj(vec3 p){return u_mvp*vec4(p.x*u_m2w,(p.y-u_zmin)*u_ky,p.z*u_m2w,1.);}\n";

  var SKY_VS = "attribute vec2 a_pos; varying vec2 q; void main(){q=a_pos;gl_Position=vec4(a_pos,.99999,1.);}";
  var SKY_FS = FHEAD + COMMON + "varying vec2 q; uniform mat4 uIV; uniform vec3 uEyeW;" +
    "void main(){vec4 a=uIV*vec4(q,1.,1.);gl_FragColor=vec4(outc(sky(normalize(a.xyz/a.w-uEyeW))),1.);}";

  var TER_VS = "attribute vec3 a_position; attribute vec2 a_texcoord; uniform mat4 u_mvp; uniform float u_m2w,u_ky,u_zmin;" +
    "varying vec3 w; varying vec2 uv;" +
    "void main(){uv=a_texcoord;w=vec3(a_position.x/u_m2w,a_position.y/u_ky+u_zmin,a_position.z/u_m2w);gl_Position=u_mvp*vec4(a_position,1.);}";
  var TER_FS = FHEAD + COMMON +
    "varying vec3 w; varying vec2 uv; uniform sampler2D uSat,uHm; uniform vec2 uTx; uniform float uZr,uZmin,uCell,uHasSat;" +
    "float hgt(vec2 t){vec4 h=texture2D(uHm,t);return uZmin+(h.r+h.g/256.)*uZr;}" +
    "void main(){if(w.y<uClip)discard;float d=distance(w,uEye);" +
    " vec3 c=uHasSat>.5?texture2D(uSat,uv).rgb:vec3(.45,.44,.40);" +
    " c=lin(c);float l=dot(c,vec3(.3,.59,.11));c=mix(vec3(l),c,.72);c=c/(1.+.9*l)*1.02;" +   // sunny picture under a grey sky
    " c+=.045*(1.-smoothstep(0.,.06,l))*vec3(.9,1.,1.05);" +                               // lift the baked sun shadows
    " float near=1.-smoothstep(20.,160.,d);c*=1.+near*(.34*(fbm(w.xz*3.1)-.5)+.22*(vn(w.xz*17.)-.5));" +
    " vec3 n=normalize(vec3(hgt(uv-vec2(uTx.x,0.))-hgt(uv+vec2(uTx.x,0.)),2.*uCell,hgt(uv-vec2(0.,uTx.y))-hgt(uv+vec2(0.,uTx.y))));" +
    " float grey=1.-smoothstep(.02,.10,max(c.r,max(c.g,c.b))-min(c.r,min(c.g,c.b)));c*=.70;" +
    " c*=amb(n);vec3 v=normalize(uEye-w);float pud=smoothstep(.50,.66,fbm(w.xz*.23))*grey*uStorm;" +
    " vec3 r=reflect(-v,normalize(n+vec3(vn(w.xz*2.+uT)-.5,0.,vn(w.zx*2.-uT)-.5)*.05));" +
    " float f=.03+.97*pow(1.-max(dot(n,v),0.),5.);c=mix(c,sky(vec3(r.x,abs(r.y),r.z)),clamp(f*(.25+.75*pud)*grey*(.4+.6*uStorm),0.,.8));" +
    " gl_FragColor=vec4(outc(haze(c,w)),1.);}";

  // buildings and trees share one fragment shader (material: 0 wall, 1 tiles, 1.5 flat roof, 2 trunk/eave, 3 leaves)
  var CITY_FS_BODY =
    "varying vec3 w,N,tc,tf; varying vec2 q; varying float mt;" +
    "uniform sampler2D uVel,uVel2,uHm; uniform float uFrac,uHmax,uZr,uZmin; uniform vec2 uSpan;" +
    "float bx(vec2 p,vec2 a,vec2 b,vec2 f){vec2 s=smoothstep(a-f,a+f,p)*(1.-smoothstep(b-f,b+f,p));return s.x*s.y;}" +
    "float lev(vec3 p){vec2 t=vec2(p.x/uSpan.x+.5,p.z/uSpan.y+.5);vec4 a=texture2D(uVel,t),b=texture2D(uVel2,t);" +
    " float dp=mix(a.b*step(.5,a.a),b.b*step(.5,b.a),uFrac)*uHmax;if(dp<.02)return -1e4;vec4 h=texture2D(uHm,t);return uZmin+(h.r+h.g/256.)*uZr+dp;}" +
    "void main(){if(w.y<uClip)discard;vec3 n=normalize(N),v=normalize(uEye-w);vec3 c;float glass=0.,ao=1.,wet=.06;" +
    " if(mt<.5){" +   // plastered wall (Alcacer photos: mostly bright white; trims painted; iron balconies)
    "  float nb=floor(tf.x+.01),fl=fract(tf.x+.01)>.25?1.:0.,hs=tf.y,H=floor(tf.z/1000.+.0001)/10.,L=mod(tf.z,1000.),x=q.x*L,y=q.y;vec2 fw=vec2(fwidth(x),fwidth(y))*.6+.004;" +
    "  c=hs<.62?vec3(.80,.79,.76):hs<.70?vec3(.80,.72,.52):hs<.76?vec3(.80,.62,.30):hs<.81?vec3(.78,.60,.57):hs<.84?vec3(.66,.62,.72):hs<.88?vec3(.66,.74,.63):hs<.94?vec3(.70,.70,.69):vec3(.60,.68,.76);if(fl>.5)c=vec3(.74,.74,.73);" +
    "  float a=fbm(vec2(x*.7+hs*90.,y*.45)),st=fbm(vec2(x*2.6+hs*40.,y*.16));c*=.84+.22*a;c*=1.-.30*smoothstep(.48,.78,st)*smoothstep(0.,H,y)*(.4+.6*uStorm);c*=1.-.28*exp(-max(y,0.)*1.3);" +
    "  float bh=fract(hs*17.3),r3=fract(hs*53.1),rq=fract(hs*31.7);bool hb=fl<.5&&bh<.62;vec3 bc=bh<.26?vec3(.14,.26,.50):bh<.46?vec3(.74,.52,.14):bh<.58?vec3(.42,.42,.40):vec3(.42,.14,.10);" +
    "  vec3 tc2=hb?bc:(r3<.7?vec3(.86,.85,.82):vec3(.66,.64,.60));" +   // trims: the base-band colour, or white / stone mouldings
    "  vec3 jc=r3<.35?vec3(.12,.26,.17):r3<.62?vec3(.86,.86,.84):r3<.88?vec3(.28,.16,.09):vec3(.14,.22,.40);" +   // window joinery
    "  if(hb)c=mix(c,bc*(.8+.3*a),1.-smoothstep(.85-fw.y,.85+fw.y,y));" +
    "  if(fl<.5&&rq<.55){float qd=min(x,L-x);c=mix(c,tc2*(.9+.15*a),1.-smoothstep(.32-fw.x,.32+fw.x,qd));}" +   // corner quoins
    "  if(fl<.5){float cy=H-y;c=mix(c,tc2*1.02,1.-smoothstep(.40-fw.y,.40+fw.y,cy));c*=1.-.30*smoothstep(.40,.50,cy)*(1.-smoothstep(.50,.70,cy));}" +   // cornice + shadow
    "  if(nb>.5&&L/nb>1.7){float bay=floor(q.x*nb),cx=(fract(q.x*nb)-.5)*L/nb,f=floor(y/3.05),fy=y-f*3.05;float ok=step(f*3.05+2.75,H)*step(0.,y);" +
    "   float r=h1(vec2(bay+hs*771.,f+hs*133.)),r2=h1(vec2(bay*3.+hs*51.,f*7.+hs*313.));" +
    "   float hw=fl>.5?min(1.,L/nb*.36):min(.46,L/nb*.26);vec2 A=vec2(-hw,.90),B=vec2(hw,2.45);bool door=f<.5&&r>.55&&fl<.5;if(door)A.y=-1.;bool bal=f>.5&&r2>.66&&fl<.5;if(bal)A.y=.05;" +
    "   if(ok>.5&&!(r<.07)){float fr=bx(vec2(cx,fy),A-vec2(.14,door?0.:.14),B+.14,fw),in_=bx(vec2(cx,fy),A,B,fw);" +
    "    vec3 fc=fl>.5?vec3(.60,.58,.54):tc2;" +
    "    c=mix(c,fc,fr*.92);float mull=(1.-smoothstep(.03,.03+fw.x*1.5,abs(cx)-.02))+(1.-smoothstep(.03,.03+fw.y*1.5,abs(fy-(B.y-.55))-.015));vec3 gc=vec3(.030,.034,.038);" +
    "    if(door){gc=r2<.4?vec3(.13,.065,.035):r2<.7?vec3(.05,.11,.075):vec3(.26,.25,.24);glass=0.;}" +
    "    else if(r2<.28){gc=jc*(.80+.20*step(.5,fract(fy*9.)));}" +   // closed shutters
    "    else{glass=in_*.9;gc=mix(gc,jc,clamp(mull,0.,1.)*.85);if(r>.90||(r>.55&&uDay<.5))gc+=vec3(.75,.44,.17)*.85*smoothstep(-.4,.9,fy-1.1)*(1.+2.5*(1.-uDay));}" +
    "    c=mix(c,gc,in_);c*=1.-.45*in_*smoothstep(B.y-.28,B.y,fy);" +
    "    if(bal){float rb=bx(vec2(cx,fy),vec2(-hw-.18,0.),vec2(hw+.18,1.02),fw);float bars=1.-smoothstep(.012,.012+fw.x,abs(fract(cx/.11)-.5)*.11);" +   // iron balcony
    "     float rail=1.-smoothstep(.03,.03+fw.y,abs(fy-1.)),low=1.-smoothstep(.03,.03+fw.y,abs(fy-.12));float iron=rb*clamp(bars*step(.12,fy)+rail+low,0.,1.);" +
    "     c=mix(c,vec3(.05,.05,.055),iron*.95);glass*=1.-iron;c=mix(c,vec3(.72,.71,.68),bx(vec2(cx,fy),vec2(-hw-.26,-.07),vec2(hw+.26,.07),fw));}}}" +
    "  ao=.72+.28*smoothstep(0.,2.4,H-y);ao*=.80+.20*smoothstep(0.,4.,y);" +
    "  float lv=lev(w-vec3(n.x,0.,n.z)*1.2);c*=1.-.42*(1.-smoothstep(lv+.05,lv+.55+.3*a,w.y));" +   // wet line at the forecast water level
    " }else if(mt<1.25){" +   // clay tiles
    "  float fa=fwidth(q.x),fu=fwidth(q.y);c=tc;float sd=fbm(w.xz*.9),tl=h1(floor(vec2(q.x/.24,q.y/.40)));float kf=1.-smoothstep(.05,.20,max(fa,fu));" +
    "  c=lin(c*1.02);c*=.72+.52*sd;c*=mix(1.,.72+.56*tl,.35+.4*kf);c=mix(c,vec3(.085,.085,.060),.50*smoothstep(.50,.80,fbm(w.zx*.55+7.)));" +
    "  float rd=.5+.5*cos(q.x/.24*2.*PI);c*=mix(1.,.55+.62*rd,kf);c*=mix(1.,.78+.30*fract(q.y/.40),1.-smoothstep(.06,.30,fu));c*=.86;wet=.30*uStorm;" +
    "  n=normalize(n+vec3(vn(w.xz*5.)-.5,0.,vn(w.zx*5.)-.5)*.10);" +
    " }else if(mt<1.75){c=lin(tc)*.8;c*=.75+.5*fbm(w.xz*.6);wet=.5*uStorm;float pd=smoothstep(.5,.62,fbm(w.xz*.35+3.))*uStorm;wet+=.4*pd;c*=1.-.35*pd;" +
    " }else if(mt<2.5){c=tc*(.84+.16*n.y);ao=.92;wet=.1;" +
    " }else if(mt<2.9){float yy=w.y,hz=dot(w.xz,vec2(.71,.71))+dot(w.xz,vec2(.71,-.71))*.6,cr=fract(yy/.85);" +   // masonry: rammed-earth courses, weathering
    "  c=tc*(.80+.30*fbm(vec2(hz*.8,yy*1.6)));c*=1.-.20*(1.-smoothstep(0.,.07,cr));c*=1.-.16*smoothstep(.55,.8,fbm(vec2(hz*2.2,yy*.25)));ao=.85;wet=.08;" +
    " }else if(mt<3.5){" +   // leaves
    "  vec2 u=q-.5;float an=atan(u.y,u.x),rr=length(u);float k=.34+.09*sin(an*4.+tc.x*90.)+.09*sin(an*11.+tc.y*160.);if(rr>k||vn(q*9.+tc.xy*190.)<.36)discard;" +
    "  c=tc*tc*2.6*(.72+.55*vn(q*9.+tc.yz*70.));c=mix(c,vec3(dot(c,vec3(.33))),.12);ao=1.;wet=.10;n=normalize(n);" +
    " }else{float sf=floor(tc.x+.01),hw=tc.y,al=q.x,ac=q.y;float fa=fwidth(al)+fwidth(ac)+1e-4;ao=1.;" +   // street surfaces (realistic_roads.py)
    "  if(sf<.5){c=vec3(.15,.15,.16)*(.82+.30*fbm(w.xz*1.1))*(.9+.2*vn(w.xz*11.));c*=1.+.18*smoothstep(.62,.82,fbm(w.xz*.12+4.));wet=.22+.55*uStorm;" +   // asphalt
    "   if(tc.z>.5){float k=(1.-smoothstep(.03,.03+fa*.7,abs(ac)-.06))*step(.45,fract(al/7.));float e=1.-smoothstep(.03,.03+fa*.7,abs(abs(ac)-(hw-.4))-.06);c=mix(c,vec3(.78,.78,.74),clamp(k+e,0.,1.)*.85);}" +
    "  }else if(sf<1.5||(sf>3.5&&sf<4.5)){vec2 sz=sf<1.5?vec2(.11,.11):vec2(.20,.10);vec2 g=vec2(al,ac)/sz;g.x+=.5*step(.5,fract(g.y*.5));vec2 id=floor(g),f=fract(g);" +   // granite setts / paving blocks
    "   float j=min(min(f.x,1.-f.x),min(f.y,1.-f.y));float kf=1.-smoothstep(.15,.6,fa/sz.y);" +
    "   c=(sf<1.5?vec3(.47,.44,.40):vec3(.56,.55,.53))*(.74+.40*h1(id+7.));c*=mix(1.,.40+.60*smoothstep(.03,.14,j),kf);c*=.85+.25*fbm(w.xz*.5);wet=.30+.55*uStorm;" +
    "  }else if(sf<2.5){vec2 jt=vec2(vn(w.xz*4.3),vn(w.zx*4.7))*1.3+vec2(vn(w.xz*13.),vn(w.zx*11.))*.35;vec2 g=w.xz/.065+jt;vec2 id=floor(g),f=fract(g);float j=min(min(f.x,1.-f.x),min(f.y,1.-f.y));float kf=1.-smoothstep(.10,.4,fa/.075);" +   // white limestone calcada
    "   c=vec3(.72,.70,.65)*(.82+.26*h1(id));c*=mix(1.,.55+.45*smoothstep(.05,.18,j),kf);c*=.82+.25*fbm(w.xz*.4);" +
    "   float bd=step(hw-.32,abs(ac))*step(abs(ac),hw-.12)*step(.9,hw);c=mix(c,vec3(.12,.12,.12),bd*.85*kf);wet=.25+.5*uStorm;" +   // dark basalt border
    "  }else if(sf<3.5){c=vec3(.45,.38,.28)*(.72+.42*fbm(w.xz*.7));c*=.9+.15*vn(w.xz*6.);wet=.04+.35*uStorm;" +   // earth / gravel
    "  }else if(sf<5.5){float pl=fract(al/.18);c=vec3(.38,.28,.18)*(.8+.3*h1(vec2(floor(al/.18),0.)))*(1.-.5*(1.-smoothstep(0.,.08,min(pl,1.-pl))));wet=.15;" +   // timber
    "  }else{c=vec3(.70,.69,.66)*(.85+.2*fbm(w.xz*2.));wet=.2;}}" +   // kerb stone
    " c*=amb(n)*ao;vec3 r=reflect(-v,n);float f=.03+.97*pow(1.-max(dot(n,v),0.),5.);vec3 sr=sky(vec3(r.x,abs(r.y),r.z));" +
    " c=mix(c,sr,clamp(f*wet*1.6,0.,.55));if(glass>0.)c=mix(c,sr*.85,glass*clamp(.16+f,0.,.9));" +
    " gl_FragColor=vec4(outc(haze(c,w)),1.);}";
  var CITY_FS = "#extension GL_OES_standard_derivatives : enable\n" + FHEAD + COMMON + CITY_FS_BODY;

  var BLD_VS = "attribute vec3 a_p,a_n,a_t; attribute vec2 a_q; attribute float a_m;" + TOWORLD +
    "varying vec3 w,N,tc,tf; varying vec2 q; varying float mt;" +
    "void main(){w=a_p;N=a_n;q=a_q;mt=a_m;tc=a_t;tf=a_t;gl_Position=proj(w);}";

  // trees: one shared crown (leaf quads around a lumpy sphere) + trunk, instanced per tree (x, ground y, z, radius)
  var TREE_VS = "attribute vec3 a_o,a_c,a_n; attribute vec2 a_q; attribute float a_k,a_s; attribute vec4 a_i;" + TOWORLD +
    "uniform float uT;varying vec3 w,N,tc,tf; varying vec2 q; varying float mt;" +
    "float hs(float x){return fract(sin(x)*43758.5453);}" +
    "void main(){float r=a_i.w,hg=r*.88+1.7,ang=hs(a_i.x*.137+a_i.z*.311)*6.2832,cs=cos(ang),sn=sin(ang);" +
    " mat2 R=mat2(cs,-sn,sn,cs);vec3 o=a_o,c=a_c,nn=a_n;o.xz=R*o.xz;c.xz=R*c.xz;nn.xz=R*nn.xz;" +
    " float hue=.85+.3*hs(a_i.x*.71+a_i.z*.23);" +
    " if(a_k<.5){w=a_i.xyz+vec3(0.,hg,0.)+o*r*vec3(1.,.95,1.)+c*(.75+r/9.);mt=3.;tc=vec3(.175*hue,.205,.110*hue)*a_s*1.12;" +
    "  w.x+=.07*sin(uT*1.9+w.x*.35+w.z*.2)*(a_q.y+.3);w.z+=.05*sin(uT*2.3+w.z*.4)*(a_q.x+.3);}" +
    " else{float wd=(.13+.035*r)*(1.-.45*o.y);w=a_i.xyz+vec3(o.x*wd,-.5+o.y*(hg+.5),o.z*wd);mt=2.;tc=vec3(.115,.095,.080);}" +
    " N=nn;q=a_q;tf=vec3(0.);gl_Position=proj(w);}";

  // water: the viewer's own water vertex shader (same surface as the normal view) + a realistic fragment shader
  var WATER_FS = FHEAD + COMMON +
    "varying vec2 v_uv; varying float v_depth; varying vec3 v_world_pos; varying vec2 v_flow; varying float v_keep;" +
    "uniform sampler2D uR; uniform vec2 uRes; uniform float uHasR,u_m2w,u_ky,u_zmin,uRain;" +
    "vec2 g2(vec2 p){float e=.35;return vec2(vn(p+vec2(e,0))-vn(p-vec2(e,0)),vn(p+vec2(0,e))-vn(p-vec2(0,e)));}" +
    "vec2 rings(vec2 p,float s,float o){vec2 r=vec2(0);p/=s;vec2 ip=floor(p);for(int j=-1;j<=1;j++)for(int i=-1;i<=1;i++){vec2 c=ip+vec2(float(i),float(j));" +
    " float ph=uT*(1.15+.5*h1(c+o))+h1(c*1.7+o)*9.;float k=floor(ph),t=ph-k;vec2 qq=c+h2(c+k*7.3+o);vec2 dl=p-qq;float dd=length(dl);float R=t*.95;" +
    " float a=(1.-t)*(1.-t)*smoothstep(0.,.08,t);r+=dl/(dd+1e-3)*sin((dd-R)*30.)*exp(-pow((dd-R)*11.,2.))*a;}return r;}" +
    "void main(){float dp=v_depth;if(v_keep<.5||dp<.001)discard;" +
    " vec3 w=vec3(v_world_pos.x/u_m2w,v_world_pos.y/u_ky+u_zmin,v_world_pos.z/u_m2w);float d=distance(w,uEye);vec3 v=normalize(uEye-w);" +
    " vec2 fv=vec2(v_flow.x,-v_flow.y);float sp=length(fv);vec2 fl=sp>.02?fv/sp*min(sp*1.4,1.6):vec2(-.25,-.15);" +   // pattern drifts with the forecast flow
    " vec2 p=w.xz;float fd=1./(1.+d*.010);" +
    " vec2 g=g2(p*.22-fl*uT*.16)*.055+g2(p*.75-fl*uT*.50+9.)*.050*fd+g2(p*2.6-fl*uT*1.1)*.038*fd*fd+g2(p*7.+vec2(uT*1.9,-uT*1.4))*.030*fd*fd*fd;" +
    " float rk=(1.-smoothstep(25.,110.,d))*uRain;if(rk>0.)g+=rk*(rings(p,.75,0.)*.16+rings(p+3.3,.46,5.)*.11);" +
    " vec3 n=normalize(vec3(-g.x,1.,-g.y));float cs=max(dot(n,v),0.);float f=.05+.95*pow(1.-cs,3.4);f=min(f,.86);" +
    " vec3 r;if(uHasR>.5){vec2 su=gl_FragCoord.xy/uRes;vec2 of=vec2(n.x,n.z)*vec2(.55,.9)*(.35+.65*fd);" +
    "  r=texture2D(uR,clamp(su+vec2(of.x*.25,-abs(of.y)*.20-of.y*.15),.001,.999)).rgb;r=pow(r,vec3(2.2))*.92;}" +
    " else{vec3 rd=reflect(-v,n);r=sky(vec3(rd.x,abs(rd.y),rd.z))*.8;}" +
    " float md=fbm(p*.035-fl*uT*.03)*.6+fbm(p*.22-fl*uT*.12)*.4;vec3 b=mix(vec3(.105,.079,.050),vec3(.165,.128,.083),smoothstep(.3,.7,md));" +
    " vec3 bc=mix(vec3(.036,.064,.068),vec3(.052,.082,.080),smoothstep(.3,.7,md));b=mix(bc,b,uTurb);b*=amb(vec3(0,1,0))*.86;" +   // estuary green-grey (webcam) .. flood brown (high river flow)
    " float tr=exp(-dp*mix(9.,24.,uTurb));float ed=smoothstep(0.,.05,dp);vec3 c=mix(b,r,f);" +
    " float sc=smoothstep(.62,.80,fbm(p*.9-fl*uT*.3+fbm(p*.3)*3.))*.10*fd*(.5+sp);c=mix(c,mix(vec3(.30,.33,.33),vec3(.42,.39,.33),uTurb),clamp(sc*(.4+.6*uTurb),0.,.3));" +
    " float a=clamp(1.-tr*(1.-f),0.,1.)*ed;gl_FragColor=vec4(outc(haze(c,w)),a);}";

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
  }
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
    this.on = on; this.ui();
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
    var wvs = document.getElementById("water-vs").textContent;
    this.P = {
      sky: compile(gl, SKY_VS, SKY_FS), ter: compile(gl, TER_VS, TER_FS), bld: compile(gl, BLD_VS, CITY_FS),
      tree: compile(gl, TREE_VS, CITY_FS), water: compile(gl, wvs, WATER_FS), rain: compile(gl, RAIN_VS, RAIN_FS),
    };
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
    var key = Math.round(eyeM[0] / 6) + ":" + Math.round(eyeM[2] / 6) + ":" + Math.round(Math.atan2(fw[0], fw[2]) * 8) + ":" + this.quality;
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
    var R = this.quality === 0 ? 700 : 3000, Rd = this.quality === 0 ? 200 : this.quality === 1 ? 600 : 1200, tl = [];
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
  };

  Realistic.prototype._common = function (p, U) {
    var gl = this.v.gl;
    gl.useProgram(p);
    gl.uniform1f(p.u("uT"), U.T); gl.uniform3fv(p.u("uEye"), U.eyeM); gl.uniform1f(p.u("uClip"), U.clip);
    gl.uniform1f(p.u("uDay"), U.day); gl.uniform1f(p.u("uStorm"), U.storm);
    gl.uniform1f(p.u("uCloud"), U.cloud); gl.uniform1f(p.u("uTurb"), U.turb);
    gl.uniformMatrix4fv(p.u("u_mvp"), false, U.mvp);
    gl.uniform1f(p.u("u_m2w"), U.m2w); gl.uniform1f(p.u("u_ky"), U.ky); gl.uniform1f(p.u("u_zmin"), U.zmin);
  };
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
    gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, v.satelliteTex || v.hillshadeTex); gl.uniform1i(p.u("uSat"), 0);
    gl.activeTexture(gl.TEXTURE1); gl.bindTexture(gl.TEXTURE_2D, v.heightmapTex); gl.uniform1i(p.u("uHm"), 1);
    gl.uniform2f(p.u("uTx"), 1 / m.width, 1 / m.height); gl.uniform1f(p.u("uZr"), m.z_max - m.z_min);
    gl.uniform1f(p.u("uZmin"), m.z_min); gl.uniform1f(p.u("uCell"), m.cellsize);
    gl.uniform1f(p.u("uHasSat"), v.satelliteTex && v.useSatellite ? 1 : 0);
    gl.bindBuffer(gl.ARRAY_BUFFER, v.terrainVBO);
    ls = [attr(gl, p, "a_position", 3, 20, 0, false, ext), attr(gl, p, "a_texcoord", 2, 20, 12, false, ext)];
    if (U.mirror && this._coarse()) {            // the mirror is blurred by the ripples: a coarse terrain is enough
      gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, this.cIBO);
      gl.drawElements(gl.TRIANGLES, this.cN, this.cType, 0);
    } else {
      gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, v.terrainIBO);
      gl.drawElements(gl.TRIANGLES, v.terrainMesh.nIndices, v.terrainMesh.useUint32 ? gl.UNSIGNED_INT : gl.UNSIGNED_SHORT, 0);
    }
    off(gl, ls, ext);
    // buildings
    p = this.P.bld; this._common(p, U); this._cityTex(p, S);
    gl.bindBuffer(gl.ARRAY_BUFFER, this.bBuf);
    ls = [attr(gl, p, "a_p", 3, 48, 0, false, ext), attr(gl, p, "a_n", 3, 48, 12, false, ext), attr(gl, p, "a_q", 2, 48, 24, false, ext),
          attr(gl, p, "a_m", 1, 48, 32, false, ext), attr(gl, p, "a_t", 3, 48, 36, false, ext)];
    this.drawTiles.forEach(function (t) { gl.drawArrays(gl.TRIANGLES, t[2], t[3]); });
    off(gl, ls, ext);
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
  // index buffer over the viewer's terrain vertices taking every k-th row and column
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
    gl.uniform1f(p.u("uFrac"), v.timeFrac || 0); gl.uniform1f(p.u("uHmax"), m.h_max || 0);
    gl.uniform1f(p.u("uZr"), m.z_max - m.z_min); gl.uniform1f(p.u("uZmin"), m.z_min);
    gl.uniform2f(p.u("uSpan"), m.width * m.cellsize, m.height * m.cellsize);
  };

  Realistic.prototype.render = function (S) {
    if (!this.on || !this.ready) return false;
    var v = this.v, gl = S.gl, m = v.meta, ext = this.inst, now = performance.now();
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
    // mirror of the town in the water near the eye
    var lvl = this._levelNear(S.velTex, eyeM), hasR = false;
    if (lvl !== null && this.quality >= 2 && v.showWater && eyeM[1] > lvl + .2) {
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
    gl.bindFramebuffer(gl.FRAMEBUFFER, null); gl.viewport(0, 0, S.cw, S.ch);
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
      gl.activeTexture(gl.TEXTURE2); gl.bindTexture(gl.TEXTURE_2D, v.heightmapTex); gl.uniform1i(p.u("u_heightmap"), 2);
      gl.activeTexture(gl.TEXTURE3); gl.bindTexture(gl.TEXTURE_2D, hasR ? this.rTex : v.heightmapTex); gl.uniform1i(p.u("uR"), 3);
      gl.uniform1f(p.u("u_time_frac"), v.timeFrac || 0); gl.uniform1f(p.u("u_h_max"), m.h_max);
      gl.uniform1f(p.u("u_z_range"), m.z_max - m.z_min); gl.uniform1f(p.u("u_exaggeration"), v.exaggeration);
      gl.uniform2f(p.u("u_texel_size"), 1 / m.width, 1 / m.height);
      gl.uniform2f(p.u("u_vel_range_x"), m.vx_min, m.vx_max); gl.uniform2f(p.u("u_vel_range_y"), m.vy_min, m.vy_max);
      gl.uniform2f(p.u("uRes"), S.cw, S.ch); gl.uniform1f(p.u("uHasR"), hasR ? 1 : 0); gl.uniform1f(p.u("uRain"), rain);
      gl.bindBuffer(gl.ARRAY_BUFFER, v.terrainVBO);
      ls = [attr(gl, p, "a_position", 3, 20, 0, false, ext), attr(gl, p, "a_texcoord", 2, 20, 12, false, ext)];
      gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, v.terrainIBO);
      gl.drawElements(gl.TRIANGLES, v.terrainMesh.nIndices, v.terrainMesh.useUint32 ? gl.UNSIGNED_INT : gl.UNSIGNED_SHORT, 0);
      off(gl, ls, ext);
      gl.disable(gl.POLYGON_OFFSET_FILL); gl.depthMask(true); gl.disable(gl.BLEND);
    }
    // falling rain, only when the forecast has rain
    if (rain > .01) {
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
    this._watch(now);
    return true;
  };

  // too slow: drop the mirror, then switch off. Median frame time over ~3 s windows; loading stalls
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
    if (ms > 55 && this.quality >= 2) { this.quality = 1; this._cullKey = ""; this._strikes = 0; return; }
    this._strikes = ms > 85 ? (this._strikes || 0) + 1 : 0;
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
      "Vista ilustrativa: edifícios" + (lidar ? "" : " (alturas estimadas)") + ", fachadas, ruas, monumentos, pontes e árvores são desenhados a partir de fotografias e do OpenStreetMap, não medidos. A profundidade e a extensão da água vêm da previsão.",
      "Illustrative view: buildings" + (lidar ? "" : " (estimated heights)") + ", house fronts, streets, monuments, bridges and trees are drawn from photographs and OpenStreetMap, not measured. Water depth and extent come from the forecast.",
      "Vista ilustrativa: edificios" + (lidar ? "" : " (alturas estimadas)") + ", fachadas, calles, monumentos, puentes y árboles están dibujados a partir de fotografías y OpenStreetMap, no medidos. La profundidad y la extensión del agua vienen de la previsión.");
  };
  Realistic.prototype.ui = function () {
    var b = this.btn, l = this.lab;
    if (b) {
      b.classList.toggle("active", this.on);
      b.setAttribute("aria-pressed", this.on ? "true" : "false");
      b.textContent = this.loading ? txt("A carregar…", "Loading…", "Cargando…") : "🏘 " + txt("Vista realista", "Realistic view", "Vista realista");
    }
    if (l) { l.hidden = !this.on; l.textContent = this.label(); }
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
    this.lab = l; this.ui();
    window.addEventListener("hashchange", function () { lang = (location.hash.match(/lang=(pt|en|es)/) || [0, lang])[1]; self.ui(); });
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
