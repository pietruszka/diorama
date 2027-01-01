"""Próba A3: w kwadracie 10 x 10 m podmienia runo na rośliny z planu (wejscie/runo-plan.csv) i maluje pod nimi igliwie z mchem.

Nie buduje sceny od nowa: otwiera gotowy wynik/diorama.blend i zapisuje kopię do folderu próby.

    DIORAMA_WYNIK=build/proba-a3 python blender/proba_a3.py && cd web && DIORAMA_WYNIK=build/proba-a3 npm run optimize-model
"""
import csv, os, shutil, sys
import numpy as np
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
import bpy
import config as cfg,scene
assert cfg.TRIAL,'ustaw DIORAMA_WYNIK, żeby nie nadpisać gotowej sceny'
SRC=os.path.join(cfg.ROOT,'wynik','diorama.blend')
bpy.ops.wm.open_mainfile(filepath=SRC)
from mathutils import Matrix,Vector
from mathutils.bvhtree import BVHTree
from common import noise3,sample,save_image,smoothstep
os.makedirs(cfg.OUT,exist_ok=True)
X0,X1,Y0,Y1=20,30,76,86
N=dict(buckler_full='paproc01',buckler_rusty='paproc02',ladyfern_tall='paproc03',ladyfern_young='paproc04',hairgrass='trawa01',hairgrass_heads='trawa02',woodrush='trawa03',dry_grass='trawa04',sparse_grass='trawa05',
 bilberry_a='borowka1',bilberry_b='borowka2',bilberry_red='borowka3',spruce_l='siewka1',spruce_s='siewka2',rowan_green='siewka3',rowan_orange='siewka4')
P=('paproc','trawa','borowka','szczawik','konwalijka','mech','siewka','grzyb')
inb=lambda x,y:X0<x<X1 and Y0<y<Y1
def mapxy(o):
    t=o.matrix_world.translation;return t.x+60,45-t.y
assert abs(cfg.to_blender(25,81)[0]+35)<1e-6 and abs(cfg.to_blender(25,81)[1]+36)<1e-6,cfg.to_blender(25,81)
grunt=bpy.data.objects['grunt'];me=grunt.data
bvh=BVHTree.FromPolygons([v.co[:] for v in me.vertices],[p.vertices[:] for p in me.polygons])
trees=[mapxy(o) for o in bpy.data.objects if o.type=='MESH' and o.data.name.startswith(('swierk','sosna','lisciaste'))]
gone={}
for o in list(bpy.data.objects):
    if o.type=='MESH' and o.data.name.startswith(P) and inb(*mapxy(o)):
        gone[o.data.name]=gone.get(o.data.name,0)+1;bpy.data.objects.remove(o)
rng=np.random.default_rng(3);put={};bil=[];gra=[];skip=0
for r in csv.DictReader(open(os.path.join(cfg.INPUT,'runo-plan.csv'))):
    x,y=float(r['x_cm']),float(r['y_cm'])
    if not inb(x,y): continue
    if min(np.hypot(x-a,y-b) for a,b in trees)<.33: skip+=1;continue
    n=N[r['model']];s,h=float(r['scale']),float(r['height_scale'])
    if n.startswith('borowka'): h=s/1.4*1.08;bil.append((x,y))
    elif n.startswith('trawa'): gra.append((x,y))
    bx,by=cfg.to_blender(x,y);z=bvh.ray_cast(Vector((bx,by,50)),Vector((0,0,-1)))[0].z
    me2=bpy.data.meshes[n];o=bpy.data.objects.new(f'{n}.p{len(bpy.data.objects)}',me2);o.parent=bpy.data.objects[n+'_grupa']
    up=Vector((rng.normal(0,.05),rng.normal(0,.05),1)).normalized()
    o.matrix_local=Matrix.Translation((bx,by,z-.012))@up.to_track_quat('Z','Y').to_matrix().to_4x4()@Matrix.Rotation(np.radians(float(r['rotation_deg'])),4,'Z')@Matrix.Diagonal((s,s,h,1))
    bpy.context.scene.collection.objects.link(o);put[n]=put.get(n,0)+1
print('BYLO',gone,sum(gone.values()));print('JEST',put,sum(put.values()),'pominiete przy pniach',skip)
# grunt: gęstość krzewinek i traw jako miękkie plamy
def dens(pts,X,Y,r):
    d=np.zeros(X.shape)
    for a,b in pts: d+=np.exp(-((X-a)**2+(Y-b)**2)/(2*r*r))
    return d
def box(X,Y): return smoothstep(0,1,np.minimum(np.minimum(X-X0,X1-X),np.minimum(Y-Y0,Y1-Y)))
v=np.array([p.co[:] for p in me.vertices]);X,Y=v[:,0]+60,45-v[:,1]
c=np.zeros(len(v)*4);ca=me.color_attributes['Color'];ca.data.foreach_get('color',c);c=c.reshape(-1,4)
q=(X>X0-1)&(X<X1+1)&(Y>Y0-1)&(Y<Y1+1)
import terrain
road=terrain.path_weight(X[q],Y[q])
k=box(X[q],Y[q])*(1-road)
B=np.clip(dens(bil,X[q],Y[q],.5)/1.5,0,1);G=np.clip(dens(gra,X[q],Y[q],.45)/1.3,0,1)*(1-B)
need=np.array([.290,.200,.100]);straw=np.array([.30,.245,.115])
t=need*(1-G[:,None])+straw*G[:,None]
c[q,:3]=c[q,:3]*(1-k[:,None])+t*k[:,None];ca.data.foreach_set('color',c.ravel())
# mech w masce form (komórki 10 cm): poduszki pod krzewinkami i do metra od nich
shutil.copytree(os.path.join(cfg.ROOT,'build','tekstury'),cfg.TEX,dirs_exist_ok=True)
im=bpy.data.images.load(os.path.join(cfg.TEX,'formy.png'));im.colorspace_settings.name='Non-Color'
W,H=im.size;px=np.array(im.pixels[:],np.float32).reshape(H,W,4)[::-1,:,:3].copy()
gx,gy=np.meshgrid((np.arange(W)+.5)*cfg.W/W,(np.arange(H)+.5)*cfg.H/H)
flat=np.stack([gx,gy,np.zeros_like(gx)],-1).reshape(-1,3);n=(noise3(flat+300,1/.45)+.8*noise3(flat+330,1/1.4)).reshape(H,W)
moss=np.clip((n-.02)*4,0,1)*np.clip(dens(bil,gx,gy,.8)/2.5,0,1)*box(gx,gy)
px[...,2]=np.minimum(px[...,2],.5-.5*moss);bpy.data.images.remove(im)
bpy.data.images.remove(save_image('formy',px,data=True))
print('MECH',round(float((moss>.5).sum()*.01),1),'m2')
scene.export()
