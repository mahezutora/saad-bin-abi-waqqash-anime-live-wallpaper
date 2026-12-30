# /// script
# requires-python = ">=3.11,<3.13"
# dependencies = ["opencv-python-headless", "numpy"]
# ///
# scene_moods.py REPO WORKDIR ANIME_SOURCE/splash.png : writes scenes/night.jpg, day.jpg, dusk.jpg and WORKDIR/f_night.png
import cv2,numpy as np,sys
R,S,BAND=sys.argv[1:4]; W,H=2688,1536; G=lambda a,s:cv2.GaussianBlur(a,(0,0),s); ss=lambda a,b,x:(lambda t:t*t*(3-2*t))(np.clip((x-a)/(b-a),0,1)); lum=lambda c:c@np.float32([.114,.587,.299])
im=cv2.imread(S+"/comp.png").astype(np.float32)/255; l={k:v.astype(np.float32) for k,v in np.load(S+"/layers.npz").items()}; y,x=np.mgrid[0:H,0:W].astype(np.float32)
sky,hero=l["sky"],l["hero"]
if BAND!="-":
    b=cv2.imread(BAND).astype(np.float32)/255; m=cv2.imread(S+"/band_mask.png",0).astype(np.float32)/255; m=ss(.02,.35,m)[...,None]; o=im[712:1480,640:1984]; old=o.copy(); o[:]=o*(1-m)+b*m
    wet=ss(.28,.50,b[...,0])*ss(-.05,.06,b[...,0]-b[...,2]); r=m[...,0]*wet
    # keep splash out of the rider and city masks; horse stays where it is still dark
    sky[712:1480,640:1984]*=1-r; hero[712:1480,640:1984]*=1-r
far=cv2.imread(R+"/ANIME_SOURCE/far.png"); far=cv2.resize(far,(W,H)).astype(np.float32)/255; far=cv2.warpAffine(far,np.float32([[1,0,0],[0,1,60]]),(W,H),borderMode=cv2.BORDER_REFLECT); raw=l["raw"]; A=np.clip(sky+l["corner"],0,1)[...,None]; HH=hero[...,None]
cv2.imwrite(S+"/f_night.png",(im*255).clip(0,255).astype(np.uint8))
def mood(name,back,grade,light,rim,fill):
    v=lum(im)[...,None]; base=grade(im,v); c=raw*light; q=lum(raw)[...,None]; c=c*(.62+.75*q**.6)
    c+=l["rim"][...,None]*np.float32(rim)+l["rimL"][...,None]*np.float32(fill)+np.float32(fill)*.05
    o=base*(1-A)+back*A; o=o*(1-HH)+c*HH; cv2.imwrite(f"{S}/f_{name}.png",(o*255).clip(0,255).astype(np.uint8))
L=lum(far)[...,None]; sk=1-ss(790,900,y)[...,None]
# day: clear blue air, white clouds, warm sand
cloud=ss(.42,.80,L); blue=np.float32([.86,.62,.30])*(.62+.5*(y/900)[...,None].clip(0,1)); dsky=blue*(1-cloud)+np.float32([.99,.97,.94])*cloud*(.72+.35*L); dsky=dsky*(.78+.5*L); land=(far*np.float32([1.28,1.06,.92])+.03)*1.06; day=dsky*sk+land*(1-sk)
mood("day",day,lambda i,v:(np.clip(i,0,1)**.74)*np.float32([1.,1.04,.92])+.03,np.float32([1.02,.98,1.0])*1.12,[.75,.9,1.],[.55,.42,.22])
# dusk: the sky as painted, water catching the fire of the sun
dusk=(far**1.12)*np.float32([.92,.94,1.08]); warm=lambda i,v:(np.clip(i,0,1)**.92)*np.float32([.86,.92,1.02])+ss(.45,.95,v)*np.float32([-.30,-.08,.10])+ss(.12,.5,v)*np.float32([-.02,.03,.10])
mood("dusk",dusk,warm,np.float32([.80,.90,1.08])*.98,[.30,.66,1.1],[.40,.22,.14])
[cv2.imwrite(f"{R}/WEB_PARALLAX/scenes/{n}.jpg",cv2.imread(f"{S}/f_{n}.png"),[cv2.IMWRITE_JPEG_QUALITY,92]) for n in ("night","day","dusk")]
cv2.imwrite(S+"/moods.jpg",np.vstack([cv2.resize(cv2.imread(f"{S}/f_{n}.png"),(1120,640),interpolation=cv2.INTER_AREA) for n in ("day","dusk")]))
