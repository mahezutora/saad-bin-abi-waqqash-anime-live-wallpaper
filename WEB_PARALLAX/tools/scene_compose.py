# /// script
# requires-python = ">=3.11,<3.13"
# dependencies = ["opencv-python-headless", "numpy"]
# ///
# scene_compose.py REPO WORKDIR WAVE_X4.png WORKDIR/comp : wave painting + city + archer into one night picture, plus the layers for relighting
import cv2,numpy as np,sys
R,S,SRC,OUT=sys.argv[1:5]; W,H=2688,1536; A=R+"/WEB_PARALLAX/assets/"; rng=np.random.default_rng(5)
G=lambda a,s:cv2.GaussianBlur(a,(0,0),s); ss=lambda a,b,x:(lambda t:t*t*(3-2*t))(np.clip((x-a)/(b-a),0,1)); lum=lambda c:c@np.float32([.114,.587,.299])
def noise(s,a=1.): return cv2.resize(G(rng.normal(0,1,(max(2,int(H/s)),max(2,int(W/s/a)))).astype(np.float32),1),(W,H),interpolation=cv2.INTER_CUBIC)
y,x=np.mgrid[0:H,0:W].astype(np.float32)
w=cv2.resize(cv2.imread(SRC),(W,H),interpolation=cv2.INTER_AREA).astype(np.float32)/255; L=lum(w); g=np.load(R+"/ANIME_SOURCE/wave_geo.npz"); water=cv2.resize(g["water"],(W,H))
# city in the storm
far=cv2.resize(cv2.imread(R+"/ANIME_SOURCE/far.png"),(W,H)).astype(np.float32)/255; l=lum(far); M=np.float32([[1,0,0],[0,1,60]]); far=cv2.warpAffine(far,M,(W,H),borderMode=cv2.BORDER_REFLECT); l=lum(far)
city=(l[...,None]**1.6)*np.float32([.56,.38,.22])*1.05+np.float32([.055,.034,.018]); city+=np.exp(-np.hypot((x-1690)/620,(y-430)/420))[...,None]*np.float32([.34,.25,.13])*.75
hue=cv2.cvtColor((far*255).astype(np.uint8),cv2.COLOR_BGR2GRAY).astype(np.float32); bh=cv2.morphologyEx(hue,cv2.MORPH_BLACKHAT,np.ones((13,13))); fire=np.clip((bh-14)/22,0,1)*(y>850)*(y<1240)*ss(-.5,.7,noise(90)); city+=(G(fire,1.5)[...,None]*np.float32([.12,.52,1.])*1.8+G(fire,14)[...,None]*np.float32([.05,.30,1.])*2.6)
smoke=ss(-.2,1.4,noise(150)+.5*noise(60))*np.exp(-((y-880)/110)**2); city=city*(1-.55*smoke[...,None])+np.float32([.13,.13,.22])*.55*smoke[...,None]
# opening of the wave
P=np.float32([(50,600),(60,530),(110,503),(170,503),(230,530),(290,540),(350,530),(420,505),(500,497),(560,500),(630,512),(700,525),(750,525),(800,505),(880,470),(960,445),(1100,440),(1100,700),(0,700)])*2.625
fr=np.zeros((H,W),np.float32); cv2.fillPoly(fr,[P.astype(np.int32)],1.); solid=((G(water,3)>.5)|(fr>0)).astype(np.uint8); n,lb,st,_=cv2.connectedComponentsWithStats(1-solid,connectivity=4); hole=(lb==lb[800,1300]).astype(np.uint8); hole=cv2.dilate(hole,np.ones((3,3)),iterations=1).astype(np.float32)
dist=cv2.distanceTransform((hole>0).astype(np.uint8),cv2.DIST_L2,5); foam=ss(.36,.62,L)*(1-ss(40,130,dist)); a=ss(0,16,dist)*(1-foam); a=np.maximum(a,G(cv2.dilate(fr,np.ones((41,41))),6)*(1-ss(1650,1850,x))); img=w*(1-a[...,None])+city*a[...,None]
# the rider
h=cv2.imread(A+"pose_aim.png",-1).astype(np.float32); ar=cv2.imread(A+"arrow.png",-1).astype(np.float32); aa=ar[...,3:]/255; al=h[...,3:]/255; hc=np.dstack([h[...,:3]*(1-aa)+ar[...,:3]*aa,np.maximum(al,aa)*255])[20:1440,200:1500]; z=1.04; hc=cv2.resize(hc,None,fx=z,fy=z,interpolation=cv2.INTER_LANCZOS4).clip(0,255); X,Y=560,20; hh=min(hc.shape[0],H-Y); hc=hc[:hh]
F=np.zeros((H,W,3),np.float32); K=np.zeros((H,W),np.float32); F[Y:Y+hh,X:X+hc.shape[1]]=hc[...,:3]/255; K[Y:Y+hh,X:X+hc.shape[1]]=hc[...,3]/255
v=lum(F)[...,None]; c=(v+(F-v)*1.05)*np.float32([1.02,.80,.68])*.86; c=c*(.55+.9*v**.6)
out=lambda dx,dy,s:np.clip(K-G(np.roll(K,(dy,dx),(0,1)),s),0,1)                    # light from the glowing water on both sides, warm bounce from the fire below
c+=out(-9,5,2)[...,None]*np.float32([1.,.82,.50])*.9+out(-26,12,9)[...,None]*np.float32([.9,.55,.22])*.35+out(8,6,2)[...,None]*np.float32([.95,.62,.25])*.55+out(4,-8,4)[...,None]*np.float32([.15,.45,.95])*.4*(y>700)[...,None]
glow=G(K,40)[...,None]; img=img*(1-.25*glow*(1-K[...,None])); img=img*(1-K[...,None])+c*K[...,None]
# wave in front of the hooves, torn spray where they strike
dt=cv2.distanceTransform((np.pad(fr,((0,60),(60,60)),constant_values=1)>0).astype(np.uint8),cv2.DIST_L2,5)[:H,60:60+W]; f=G(fr,2.)*np.maximum(ss(.30,.52,G(L,1)),ss(55,95,dt)); jag=G((noise(16)*.6+noise(7)*.4),1); f=np.clip(f+0*jag,0,1); img=img*(1-f[...,None])+w*f[...,None]
rise=np.zeros(W,np.float32)
for cx,wd,ht in ((1075,60,190),(1180,70,120),(1290,55,210),(1400,60,130),(1500,60,170),(1620,65,300),(1730,70,170),(1350,420,60)): rise+=.72*ht*np.exp(-((np.arange(W)-cx)/wd)**2)
t=(1352-y)/np.maximum(rise[None]*(1+.55*noise(26,.35)+.25*noise(11,.4)),12); k=(1-ss(.62,1.,t))*(y>950)*(y<1430); hol=ss(.35,1.1,noise(15,.5)+.5*noise(7)+.7*t-.2); k=k*ss(14,60,rise)[None]*(1-hol*ss(.05,.5,t))*(1-ss(1360,1420,y)); shade=(.80+.22*noise(18,.4)-.20*ss(.5,-.2,t))[...,None].clip(.3,1)
col=np.float32([1.,.96,.88])*shade+(1-shade)*np.float32([.75,.35,.08]); img=img*(1-k[...,None])+col*k[...,None]
for i in range(0): p=(int(rng.normal(1350,420)),int(1330-abs(rng.normal(0,170)))); cv2.circle(img,p,int(abs(rng.normal(0,3))+1),(1.,.96,.88),-1,cv2.LINE_AA)
img=np.clip(img,0,1); cv2.imwrite(OUT+".png",(img*255).astype(np.uint8)); cv2.imwrite(OUT+"_s.png",cv2.resize((img*255).astype(np.uint8),(1344,768),interpolation=cv2.INTER_AREA)); np.savez_compressed(S+"/geo_comp.npz",flow=g["flow"],water=np.maximum(cv2.resize(fr,(1344,768)),g["water"]),hero=cv2.resize(K*(1-f),(1344,768),interpolation=cv2.INTER_AREA))

x0,y0=640,712; c=(img[y0:y0+768,x0:x0+1344]*255).astype(np.uint8); cv2.imwrite(S+"/band.png",c)
yy,xx=np.mgrid[0:768,0:1344].astype(np.float32); m=ss(330,430,yy)*ss(20,140,xx)*(1-ss(1200,1320,xx))*(1-ss(730,766,yy)); m=np.maximum(m,G(k[y0:y0+768,x0:x0+1344],14)*1.2*ss(40,200,xx)*(1-ss(1180,1310,xx))).clip(0,1); cv2.imwrite(S+"/band_mask.png",(m*255).astype(np.uint8))

out_=(1-ss(.12,.5,G(cv2.dilate(cv2.resize(g["water"],(W,H)),np.ones((25,25))),18)))*(1-(lb==lb[800,1300]))*(1-ss(500,820,y))*(1-ss(600,800,x))
np.savez(S+"/layers.npz",sky=(a*(1-K)*(1-f)*(1-k)).astype(np.float16),corner=(out_*(1-ss(.25,.5,L))*(1-K)).astype(np.float16),hero=(K*(1-f)*(1-k)).astype(np.float16),raw=F.astype(np.float16),rim=out(8,6,3).astype(np.float16),rimL=out(-9,5,2).astype(np.float16))
