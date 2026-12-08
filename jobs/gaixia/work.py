"""Render frames of the Battle of Gaixia diorama with Blender (bpy, Cycles CPU).
Usage: work.py --shard S --of N --out DIR [--scale 1] [--samples 48] [--frames 10,200]"""
import argparse, json, math, os, sys, time
import numpy as np
from scipy.ndimage import distance_transform_edt, gaussian_filter, map_coordinates
from PIL import Image, ImageDraw, ImageFont
import bpy
from mathutils import Vector
from bpy_extras.object_utils import world_to_camera_view
from data import *

ap = argparse.ArgumentParser()
ap.add_argument('--shard', type=int, default=0); ap.add_argument('--of', type=int, default=1)
ap.add_argument('--out', default='out'); ap.add_argument('--scale', type=float, default=1.0)
ap.add_argument('--samples', type=int, default=48); ap.add_argument('--frames', default='')
A = ap.parse_args(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else None)
os.makedirs(A.out, exist_ok=True)
T0 = time.time()
rng = np.random.default_rng(7)

bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene

# ---------------------------------------------------------------- materials
def sock(n, ident, out=False):
    return next(s for s in (n.outputs if out else n.inputs) if s.identifier == ident)
def mat(name, col, rough=.85, emit=0.0, ecol=None):
    m = bpy.data.materials.new(name); m.use_nodes = True
    b = m.node_tree.nodes['Principled BSDF']
    b.inputs['Base Color'].default_value = (*col, 1); b.inputs['Roughness'].default_value = rough
    if emit:
        b.inputs['Emission Color'].default_value = (*(ecol or col), 1); b.inputs['Emission Strength'].default_value = emit
    return m
def hexc(h):
    h = h.lstrip('#'); c = [int(h[i:i+2], 16) / 255 for i in (0, 2, 4)]
    return tuple(x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4 for x in c)

HAZE = []   # (map-range node, emission node) pairs updated per frame
def add_haze(m):
    nt = m.node_tree; N, L = nt.nodes, nt.links
    out = N['Material Output']; b = N['Principled BSDF']
    cam = N.new('ShaderNodeCameraData'); mr = N.new('ShaderNodeMapRange'); em = N.new('ShaderNodeEmission'); mx = N.new('ShaderNodeMixShader')
    L.new(cam.outputs['View Distance'], mr.inputs['Value']); mr.inputs['To Max'].default_value = .85
    L.new(mr.outputs['Result'], mx.inputs[0]); L.new(b.outputs[0], mx.inputs[1]); L.new(em.outputs[0], mx.inputs[2])
    L.new(mx.outputs[0], out.inputs['Surface']); HAZE.append((mr, em))

# ---------------------------------------------------------------- terrain from DEM
D = np.load('dem.npz'); H0 = D['h'].astype(np.float32); LON0, LAT1, ST = float(D['lon0']), float(D['lat1']), float(D['step'])
NR, NC = H0.shape
lons = LON0 + np.arange(NC) * ST; lats = LAT1 - np.arange(NR) * ST
sea = H0 <= 0
# river distance field (in degrees of latitude), normalised by each river's half-width
rn = np.full(H0.shape, 9.0, np.float32)
for wdt, pts in RIV:
    mask = np.ones(H0.shape, bool); acc = 0.0
    for (a, b), (c, d) in zip(pts[:-1], pts[1:]):
        L_ = math.hypot((c - a) * C, d - b); n = int(L_ / ST * 4) + 2
        nx, ny = -(d - b) / (L_ or 1), (c - a) * C / (L_ or 1)
        for f in np.linspace(0, 1, n):
            sx = acc + L_ * f
            off = (.018 * math.sin(sx / .21 * 6.283) + .008 * math.sin(sx / .07 * 6.283 + 1.3)) * min(f * 6, (1 - f) * 6, 1) ** .3
            lo, la = a + (c - a) * f + nx * off / C, b + (d - b) * f + ny * off
            j = int(round((lo - LON0) / ST)); i = int(round((LAT1 - la) / ST))
            if 0 <= i < NR and 0 <= j < NC: mask[i, j] = False
        acc += L_
    dist = distance_transform_edt(mask, sampling=(ST, ST * C))
    rn = np.minimum(rn, dist / max(wdt * .55, .011))
water = (rn < 1) | sea
bank = gaussian_filter(np.maximum(H0, 0), 2.5)
U2 = M2U * EXAG
wl = np.where(sea, 0.0, bank * U2 - .0012)                       # water surface
Zt = np.maximum(H0, 0) * U2
Zt = np.where(rn < 1, np.minimum(Zt, wl - .004 * (1 - rn ** 2) - .0006), Zt)
Zt = np.where(sea, np.minimum(H0, -15) * U2, Zt)
GX = X(lons)[None, :].repeat(NR, 0); GY = Y(lats)[:, None].repeat(NC, 1)

def zat(lo, la, grid=Zt):
    return float(map_coordinates(grid, [[(LAT1 - la) / ST], [(lo - LON0) / ST]], order=1)[0])
def zxy(x, y): return zat(116 + x / (K * C), 34 + y / K)

def grid_mesh(name, Z, keep=None):
    V = np.stack([GX, GY, Z], -1).reshape(-1, 3).astype(np.float32)
    ii, jj = np.meshgrid(np.arange(NR - 1), np.arange(NC - 1), indexing='ij')
    q = np.stack([ii * NC + jj, (ii + 1) * NC + jj, (ii + 1) * NC + jj + 1, ii * NC + jj + 1], -1).reshape(-1, 4)
    if keep is not None:
        k = keep[:-1, :-1] & keep[1:, :-1] & keep[1:, 1:] & keep[:-1, 1:]; q = q[k.ravel()]
    me = bpy.data.meshes.new(name); me.vertices.add(len(V)); me.vertices.foreach_set('co', V.ravel())
    me.loops.add(q.size); me.loops.foreach_set('vertex_index', q.ravel().astype(np.int32))
    me.polygons.add(len(q)); me.polygons.foreach_set('loop_start', np.arange(0, q.size, 4, dtype=np.int32))
    me.update(calc_edges=True); me.shade_smooth()
    ob = bpy.data.objects.new(name, me); sc.collection.objects.link(ob); return ob, me

terr, tme = grid_mesh('terrain', Zt)
# vertex mask: R height, G wet margin, B forest density
field = gaussian_filter(rng.normal(size=H0.shape), 7); field /= field.std()
field2 = gaussian_filter(rng.normal(size=H0.shape), 3); field2 /= field2.std()
hill = np.clip((H0 - 60) / 160, 0, 1) * (1 - np.clip((H0 - 1300) / 300, 0, 1))
forest = np.clip(hill * np.clip(field * .9 + .45, 0, 1) + (1 - hill) * np.clip(field2 * .8 - 1.1, 0, 1) * .6, 0, 1) * (~water)
wet = np.clip(1.6 - rn / 1.6, 0, 1) * (~sea)
mcol = np.stack([np.clip(H0 / 1800, 0, 1), wet, forest, np.ones_like(H0)], -1).reshape(-1, 4).astype(np.float32)
ca = tme.color_attributes.new('mask', 'FLOAT_COLOR', 'POINT'); ca.data.foreach_set('color', mcol.ravel())

tm = bpy.data.materials.new('terrain'); tm.use_nodes = True; nt = tm.node_tree; N, L = nt.nodes, nt.links
b = N['Principled BSDF']; b.inputs['Roughness'].default_value = .95
at_ = N.new('ShaderNodeAttribute'); at_.attribute_name = 'mask'
sp = N.new('ShaderNodeSeparateColor'); L.new(at_.outputs['Color'], sp.inputs[0])
tc = N.new('ShaderNodeTexCoord')
vo = N.new('ShaderNodeTexVoronoi'); vo.inputs['Scale'].default_value = 42; L.new(tc.outputs['Object'], vo.inputs['Vector'])
vs = N.new('ShaderNodeSeparateColor'); L.new(sock(vo, 'Color', True), vs.inputs[0])
ramp = N.new('ShaderNodeValToRGB'); ramp.color_ramp.interpolation = 'CONSTANT'; cr = ramp.color_ramp.elements
for pos, h in [(0, '#978a68'), (.22, '#a29270'), (.42, '#86865e'), (.6, '#a99a74'), (.78, '#8f8462'), (.9, '#7c8258')]:
    e = cr[0] if pos == 0 else cr.new(pos); e.color = (*hexc(h), 1)
L.new(vs.outputs[0], ramp.inputs[0])
nz = N.new('ShaderNodeTexNoise'); nz.inputs['Scale'].default_value = 140; L.new(tc.outputs['Object'], nz.inputs['Vector'])
def mix(fac, a, bb, name=''):
    m = N.new('ShaderNodeMix'); m.data_type = 'RGBA'
    for s, v in ((sock(m, 'Factor_Float'), fac), (sock(m, 'A_Color'), a), (sock(m, 'B_Color'), bb)):
        if isinstance(v, bpy.types.NodeSocket): L.new(v, s)
        elif isinstance(v, float): s.default_value = v
        else: s.default_value = (*v, 1)
    return sock(m, 'Result_Color', True)
def mrange(v, a, bb):
    m = N.new('ShaderNodeMapRange'); L.new(v, m.inputs['Value']); m.inputs['From Min'].default_value = a; m.inputs['From Max'].default_value = bb
    return m.outputs['Result']
geo = N.new('ShaderNodeNewGeometry'); sn = N.new('ShaderNodeSeparateXYZ'); L.new(geo.outputs['Normal'], sn.inputs[0])
c = mix(mrange(nz.outputs['Fac'], .3, .8), ramp.outputs['Color'], hexc('#8c7d5e'))
c = mix(mrange(sp.outputs['Red'], .03, .14), c, hexc('#6c6343'))
c = mix(sp.outputs['Green'], c, hexc('#5b5f3a'))
c = mix(mrange(sp.outputs['Blue'], .05, .6), c, hexc('#34402a'))
c = mix(mrange(sn.outputs['Z'], .93, .78), c, hexc('#857c6e'))
c = mix(mrange(sp.outputs['Red'], .82, .97), c, hexc('#e6e4de'))
L.new(c, b.inputs['Base Color'])
bn = N.new('ShaderNodeTexNoise'); bn.inputs['Scale'].default_value = 420; L.new(tc.outputs['Object'], bn.inputs['Vector'])
bu = N.new('ShaderNodeBump'); bu.inputs['Strength'].default_value = .25; L.new(bn.outputs['Fac'], bu.inputs['Height']); L.new(bu.outputs['Normal'], b.inputs['Normal'])
add_haze(tm); tme.materials.append(tm)

from scipy.ndimage import binary_dilation
wme_ob, wme = grid_mesh('water', wl, keep=binary_dilation(water, iterations=2))
wm = mat('water', hexc('#2e4c57'), rough=.06); wm.node_tree.nodes['Principled BSDF'].inputs['IOR'].default_value = 1.33
add_haze(wm); wme.materials.append(wm)

# ---------------------------------------------------------------- instancing helpers
TPL = bpy.data.collections.new('templates'); sc.collection.children.link(TPL)
def box(bm_v, bm_f, c, s, rz=0.0):
    (cx, cy, cz), (sx, sy, sz) = c, s
    o = len(bm_v); cs, sn_ = math.cos(rz), math.sin(rz)
    for dz in (-1, 1):
        for dx, dy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            x, y = dx * sx / 2, dy * sy / 2
            bm_v.append((cx + x * cs - y * sn_, cy + x * sn_ + y * cs, cz + dz * sz / 2))
    bm_f += [(o, o+3, o+2, o+1), (o+4, o+5, o+6, o+7), (o, o+1, o+5, o+4), (o+1, o+2, o+6, o+5), (o+2, o+3, o+7, o+6), (o+3, o, o+4, o+7)]
def cone(v, f, c, r, h, n=8, r2=0.0):
    cx, cy, cz = c; o = len(v)
    for k in range(n):
        a = 2 * math.pi * k / n; v.append((cx + r * math.cos(a), cy + r * math.sin(a), cz))
    if r2:
        for k in range(n):
            a = 2 * math.pi * k / n; v.append((cx + r2 * math.cos(a), cy + r2 * math.sin(a), cz + h))
        f += [(o + k, o + (k + 1) % n, o + n + (k + 1) % n, o + n + k) for k in range(n)]; f.append(tuple(range(o + n, o + 2 * n)))
    else:
        v.append((cx, cy, cz + h)); f += [(o + k, o + (k + 1) % n, o + n) for k in range(n)]
    f.append(tuple(range(o, o + n))[::-1])
def ico(v, f, c, r, sq=1.0):
    t = (1 + 5 ** .5) / 2; P0 = [(-1, t, 0), (1, t, 0), (-1, -t, 0), (1, -t, 0), (0, -1, t), (0, 1, t), (0, -1, -t), (0, 1, -t), (t, 0, -1), (t, 0, 1), (-t, 0, -1), (-t, 0, 1)]
    F0 = [(0,11,5),(0,5,1),(0,1,7),(0,7,10),(0,10,11),(1,5,9),(5,11,4),(11,10,2),(10,7,6),(7,1,8),(3,9,4),(3,4,2),(3,2,6),(3,6,8),(3,8,9),(4,9,5),(2,4,11),(6,2,10),(8,6,7),(9,8,1)]
    o = len(v); nrm = (1 + t * t) ** .5
    for p in P0: v.append((c[0] + r * p[0] / nrm, c[1] + r * p[1] / nrm, c[2] + r * sq * p[2] / nrm))
    f += [(o + a, o + bb, o + cc) for a, bb, cc in F0]
def template(name, parts):
    """parts: list of (material, builder) where builder(v, f) appends geometry."""
    me = bpy.data.meshes.new(name); v, f, mi = [], [], []
    for k, (m, bld) in enumerate(parts):
        n0 = len(f); bld(v, f); mi += [k] * (len(f) - n0); me.materials.append(m)
    me.from_pydata(v, [], f); me.polygons.foreach_set('material_index', mi); me.update()
    ob = bpy.data.objects.new(name, me); TPL.objects.link(ob); ob.hide_render = True; ob.hide_viewport = True; return ob

def scatter(name, tpl, pts, rot, scl, parent=None):
    me = bpy.data.meshes.new(name); me.vertices.add(len(pts)); me.vertices.foreach_set('co', np.asarray(pts, np.float32).ravel())
    me.attributes.new('rot', 'FLOAT', 'POINT').data.foreach_set('value', np.asarray(rot, np.float32))
    me.attributes.new('scl', 'FLOAT', 'POINT').data.foreach_set('value', np.asarray(scl, np.float32))
    ob = bpy.data.objects.new(name, me); sc.collection.objects.link(ob)
    if parent: ob.parent = parent
    ng = bpy.data.node_groups.new(name, 'GeometryNodeTree')
    ng.interface.new_socket('Geometry', in_out='INPUT', socket_type='NodeSocketGeometry')
    ng.interface.new_socket('Geometry', in_out='OUTPUT', socket_type='NodeSocketGeometry')
    Nn, Ln = ng.nodes, ng.links
    gi, go = Nn.new('NodeGroupInput'), Nn.new('NodeGroupOutput')
    ip = Nn.new('GeometryNodeInstanceOnPoints'); oi = Nn.new('GeometryNodeObjectInfo')
    oi.inputs['Object'].default_value = tpl; oi.inputs['As Instance'].default_value = True
    ar = Nn.new('GeometryNodeInputNamedAttribute'); ar.data_type = 'FLOAT'; ar.inputs['Name'].default_value = 'rot'
    asl = Nn.new('GeometryNodeInputNamedAttribute'); asl.data_type = 'FLOAT'; asl.inputs['Name'].default_value = 'scl'
    cx = Nn.new('ShaderNodeCombineXYZ'); Ln.new(ar.outputs['Attribute'], cx.inputs['Z'])
    e2r = Nn.new('FunctionNodeEulerToRotation'); Ln.new(cx.outputs[0], e2r.inputs[0]); Ln.new(e2r.outputs[0], ip.inputs['Rotation'])
    Ln.new(asl.outputs['Attribute'], ip.inputs['Scale'])
    Ln.new(gi.outputs[0], ip.inputs['Points']); Ln.new(oi.outputs['Geometry'], ip.inputs['Instance']); Ln.new(ip.outputs[0], go.inputs[0])
    mod = ob.modifiers.new('inst', 'NODES'); mod.node_group = ng
    return ob

# ---------------------------------------------------------------- vegetation, villages, towns
m_conif, m_bare, m_olive, m_trunk = mat('conif', hexc('#2b4230')), mat('bare', hexc('#6b5644')), mat('olive', hexc('#5a5d36')), mat('trunk', hexc('#3a2c22'))
T_con = template('t_conifer', [(m_trunk, lambda v, f: cone(v, f, (0, 0, 0), .0016, .008, 6, .0012)),
                               (m_conif, lambda v, f: [cone(v, f, (0, 0, .006 + k * .0075), .0105 - k * .0025, .014, 8) for k in range(3)])])
T_dec = template('t_bare', [(m_trunk, lambda v, f: cone(v, f, (0, 0, 0), .0016, .012, 6, .0011)),
                            (m_bare, lambda v, f: ico(v, f, (0, 0, .019), .011, 1.15))])
T_oli = template('t_olive', [(m_trunk, lambda v, f: cone(v, f, (0, 0, 0), .0015, .01, 6, .001)),
                             (m_olive, lambda v, f: ico(v, f, (0, 0, .016), .0095, .95))])
FOC = [(114.95, 33.97, .45), (117.58, 33.39, .5), (117.42, 32.85, .5), (117.45, 32.62, .4), (117.8, 32.4, .4), (118.22, 31.9, .4), (114.4, 34.35, .6)]
def sample(n, lo0, lo1, la0, la1):
    return rng.uniform(lo0, lo1, n), rng.uniform(la0, la1, n)
def dens_at(lo, la, arr):
    return map_coordinates(arr, [(LAT1 - la) / ST, (lo - LON0) / ST], order=1)
cand = [sample(900000, 112.2, 120.2, 30.0, 37.8)]
for lo, la, r in FOC: cand.append(sample(60000, lo - r * 1.2, lo + r * 1.2, la - r, la + r))
lo_ = np.concatenate([c_[0] for c_ in cand]); la_ = np.concatenate([c_[1] for c_ in cand])
focus = np.zeros_like(lo_)
for lo, la, r in FOC: focus = np.maximum(focus, (np.hypot((lo_ - lo) * C, la_ - la) < r) * 1.0)
dn = dens_at(lo_, la_, forest.astype(np.float32)) * .22 + focus * dens_at(lo_, la_, np.clip(field2 * .6 - .2, 0, 1).astype(np.float32)) * .28
dn *= dens_at(lo_, la_, (~water).astype(np.float32)) > .99
keep = rng.random(len(lo_)) < dn
lo_, la_ = lo_[keep], la_[keep]
hh = dens_at(lo_, la_, H0)
zz = map_coordinates(Zt, [(LAT1 - la_) / ST, (lo_ - LON0) / ST], order=1)
P3 = np.stack([X(lo_), Y(la_), zz - .0008], -1)
kind = np.where(hh > 220, 0, np.where(rng.random(len(lo_)) < .55, 1, 2))
for k, tpl in enumerate((T_con, T_dec, T_oli)):
    s = kind == k
    scatter('trees%d' % k, tpl, P3[s], rng.uniform(0, 6.28, s.sum()), rng.uniform(.7, 1.35, s.sum()))
print('trees', len(P3), 'at %.1fs' % (time.time() - T0), flush=True)

m_wall, m_roof, m_wood = mat('earth', hexc('#a8895f')), mat('roof', hexc('#3e3a38')), mat('wood', hexc('#6e543a'))
def house(v, f): box(v, f, (0, 0, .0022), (.0085, .0055, .0044))
def roof(v, f):
    o = len(v); a, bb, h = .0048, .0034, .0044
    v += [(-a, -bb, h), (a, -bb, h), (a, bb, h), (-a, bb, h), (-a, 0, h + .003), (a, 0, h + .003)]
    f += [(o, o + 1, o + 5, o + 4), (o + 2, o + 3, o + 4, o + 5), (o, o + 4, o + 3), (o + 1, o + 2, o + 5)]
T_house = template('t_house', [(m_wall, house), (m_roof, roof)])
hp, hr = [], []
vill = [(lo, la) for lo, la, r in FOC for _ in range(14)] + list(zip(*sample(500, 112.8, 119.5, 30.5, 37.0)))
for k, (lo, la) in enumerate(vill):
    if k < 14 * len(FOC):
        r = FOC[k // 14][2]; lo += rng.uniform(-r, r); la += rng.uniform(-r, r) * .8
    if dens_at(np.array([lo]), np.array([la]), (~water).astype(np.float32))[0] < .99 or dens_at(np.array([lo]), np.array([la]), H0)[0] > 400: continue
    cx, cy = X(lo), Y(la)
    for _ in range(rng.integers(4, 10)):
        x, y = cx + rng.normal(0, .016), cy + rng.normal(0, .016); hp.append((x, y, zxy(x, y) - .0005)); hr.append(rng.choice([0, 1.5708]) + rng.normal(0, .15))
scatter('houses', T_house, hp, hr, rng.uniform(.8, 1.3, len(hp)))

def town(v, f):
    s, t, hgt = .075, .007, .012
    for cx, cy, sx, sy in ((0, s, 2 * s + t, t), (0, -s, 2 * s + t, t), (s, 0, t, 2 * s), (-s, 0, t, 2 * s)): box(v, f, (cx, cy, hgt / 2), (sx, sy, hgt))
    for cx, cy in ((0, -s), (0, s), (s, 0), (-s, 0), (s, s), (-s, s), (s, -s), (-s, -s)): box(v, f, (cx, cy, hgt + .004), (.014, .014, .009))
def town_in(v, f):
    r2 = np.random.default_rng(3)
    for _ in range(26):
        x, y = r2.uniform(-.06, .06, 2); box(v, f, (x, y, .0035), (r2.uniform(.008, .014), r2.uniform(.006, .01), .007), r2.choice([0, 1.57]))
T_town = template('t_town', [(m_wall, town), (m_roof, town_in)])
for name, lo, la in PL:
    o = bpy.data.objects.new('town_' + name, T_town.data); sc.collection.objects.link(o)
    o.location = (X(lo), Y(la), zat(lo, la) - .002); o.rotation_euler.z = rng.uniform(-.2, .2)
    o.scale = (1.8,) * 3 if name in ('彭城', '臨淄', '壽春', '陳') else (1.2,) * 3

# ---------------------------------------------------------------- armies
SIDEC = {'han': hexc('#b3241a'), 'chu': hexc('#1f356f')}
m_skin, m_dark, m_spear, m_horse = mat('skin', hexc('#b9906c')), mat('armor', hexc('#2a2622')), mat('spear', hexc('#8a8378'), .5), mat('horse', hexc('#5a4030'))
m_side = {s: mat('tunic_' + s, c) for s, c in SIDEC.items()}
def inf_tpl(s):
    return template('inf_' + s, [(m_side[s], lambda v, f: box(v, f, (0, 0, .0042), (.0032, .0026, .0066))),
                                 (m_dark, lambda v, f: box(v, f, (0, 0, .0012), (.0026, .0022, .0024))),
                                 (m_skin, lambda v, f: ico(v, f, (0, 0, .0088), .0016)),
                                 (m_spear, lambda v, f: box(v, f, (.0006, .0021, .0085), (.0005, .0005, .019)))])
def cav_tpl(s):
    def horse(v, f):
        box(v, f, (0, 0, .0062), (.0115, .0038, .0045)); box(v, f, (.0068, 0, .0092), (.0036, .0026, .0052), 0)
        for dx in (-.0045, .0045):
            for dy in (-.0013, .0013): box(v, f, (dx, dy, .002), (.0012, .0012, .004))
    return template('cav_' + s, [(m_horse, horse), (m_side[s], lambda v, f: box(v, f, (-.0008, 0, .0105), (.0032, .0028, .006))),
                                 (m_skin, lambda v, f: ico(v, f, (-.0008, 0, .0148), .0015)),
                                 (m_spear, lambda v, f: box(v, f, (.002, .0022, .013), (.0005, .0005, .02)))])
TPLU = {('inf', s): inf_tpl(s) for s in SIDEC} | {('cav', s): cav_tpl(s) for s in SIDEC}

FONT = None
for fp in ('/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc', '/usr/share/fonts/opentype/noto/NotoSerifCJK-Black.ttc'):
    if os.path.exists(fp):
        for idx in range(10):
            try:
                ft = ImageFont.truetype(fp, 300, index=idx)
                if 'TC' in ' '.join(ft.getname()): FONT = (fp, idx); break
            except OSError: break
    if FONT: break
os.makedirs('/tmp/flags', exist_ok=True)
def flag_mat(ch, s):
    path = '/tmp/flags/%s_%s.png' % (s, ord(ch))
    col = {'han': (196, 40, 30), 'chu': (34, 58, 128)}[s]
    im = Image.new('RGB', (256, 192), col); d = ImageDraw.Draw(im)
    d.rectangle((8, 8, 247, 183), outline=(240, 226, 190), width=7)
    ft = ImageFont.truetype(FONT[0], 140, index=FONT[1]) if FONT else ImageFont.load_default()
    d.text((128, 98), ch, font=ft, fill=(250, 240, 214), anchor='mm'); im.save(path)
    m = bpy.data.materials.new('flag_%s_%s' % (s, ch)); m.use_nodes = True; nt = m.node_tree
    tex = nt.nodes.new('ShaderNodeTexImage'); tex.image = bpy.data.images.load(path)
    b = nt.nodes['Principled BSDF']; nt.links.new(tex.outputs['Color'], b.inputs['Base Color'])
    nt.links.new(tex.outputs['Color'], b.inputs['Emission Color']); b.inputs['Emission Strength'].default_value = 0.0
    b.inputs['Roughness'].default_value = .7
    return m
def banner(name, m, parent, pos, size):
    w, h = size; pl = .085
    me = bpy.data.meshes.new(name)
    v = [(0, 0, pl - h), (0, w, pl - h), (0, w, pl), (0, 0, pl)]
    me.from_pydata(v, [], [(0, 1, 2, 3)]); uv = me.uv_layers.new()
    for li, co in zip(range(4), [(1, 0), (0, 0), (0, 1), (1, 1)]): uv.data[li].uv = co
    me.materials.append(m)
    pv, pf = [], []; box(pv, pf, (0, -.0008, pl / 2), (.0012, .0012, pl))
    pm = bpy.data.meshes.new(name + 'p'); pm.from_pydata(pv, [], pf); pm.materials.append(m_wood)
    obs = []
    for mm, nm in ((me, name), (pm, name + 'p')):
        o = bpy.data.objects.new(nm, mm); sc.collection.objects.link(o); o.parent = parent; o.location = pos; obs.append(o)
    return obs

def formation(u, n_override=None):
    w = u['w']
    if u['kind'] == 'cav':
        n = n_override or 60; pts = []
        while len(pts) < n:
            x, y = rng.normal(0, .045), rng.normal(0, .035)
            if x > -.09: pts.append((x * .9, y + x * 0, 0))
        return np.array(pts)
    cols, rows = {10: (30, 14), 6: (22, 10), 5: (20, 9), 4: (16, 8), 3: (12, 6)}[w]
    pts = []
    for r in range(rows):
        for cc in range(cols):
            gap = (cc // 6) * .006
            pts.append((-(r * .0105) + rows * .0052, (cc * .0105 + gap) - cols * .0055, 0))
    return np.array(pts) + rng.normal(0, .0013, (len(pts), 3)) * [1, 1, 0]

for u in U:
    e = bpy.data.objects.new('U_' + u['id'], None); sc.collection.objects.link(e); u['e'] = e
    sides = ['han', 'chu'] if u.get('flip') else [u['side']]
    u['parts'] = {}
    for s in sides:
        objs = []
        variants = [(None, 60), (80, 22), (90, 10)] if u['id'] == 'xyc' else [(None, 80 if u['id'] == 'gy' else None)]
        for vi, (tmin, nn) in enumerate(variants):
            pts = formation(u, nn)
            ob = scatter('F_%s_%s_%d' % (u['id'], s, vi), TPLU[(u['kind'], s)], pts, rng.normal(0, .08, len(pts)), rng.uniform(.9, 1.1, len(pts)), e)
            objs.append((tmin, ob))
        fm = flag_mat(u['ch'], s)
        depth = .08 if u['kind'] == 'cav' else u['w'] * .006 + .02
        pos = [(depth * .6, 0, 0)] + ([(0, .1, 0), (0, -.1, 0)] if u['w'] >= 5 else [])
        fl = []
        for k, p in enumerate(pos): fl += banner('B_%s_%s_%d' % (u['id'], s, k), fm, e, p, (.05, .036) if k == 0 else (.034, .025))
        u['parts'][s] = (objs, fl)
    pts = np.array([[X(lo), Y(la), 0] for t in np.arange(u['k'][0][0], min(u.get('end', 100), 100) + 1e-6, .1) for lo, la in [at(u['k'], t)]])
    for p in pts: p[2] = zxy(p[0], p[1]) + .003
    cu = bpy.data.curves.new('trail_' + u['id'], 'CURVE'); cu.dimensions = '3D'; spl = cu.splines.new('POLY'); spl.points.add(len(pts) - 1)
    spl.points.foreach_set('co', np.c_[pts, np.ones(len(pts))].ravel().astype(np.float32))
    cu.bevel_factor_mapping_end = 'SPLINE'; cu.use_fill_caps = True
    to = bpy.data.objects.new('trail_' + u['id'], cu); sc.collection.objects.link(to)
    u['trail'] = to; u['tmat'] = {s: mat('trail_%s_%s' % (u['id'], s), SIDEC[s], emit=2.5) for s in SIDEC}
    cu.materials.append(u['tmat'][u['side']]); u['tspan'] = (u['k'][0][0], min(u.get('end', 100), 100))

# battle rings and campfires
m_ring = mat('ring', hexc('#ffcf5a'), emit=6.0)
rings = []
for e_ in EV:
    bpy.ops.mesh.primitive_torus_add(major_radius=1, minor_radius=.018, major_segments=64, minor_segments=8)
    r = bpy.context.active_object; r.data.materials.append(m_ring); r.location = (X(e_[2]), Y(e_[3]), zat(e_[2], e_[3]) + .01); rings.append(r)
m_fire = mat('fire', hexc('#ff6a12'), emit=0.0)
m_fire.node_tree.nodes['Principled BSDF'].inputs['Emission Color'].default_value = (1, .32, .06, 1)
fires = []
cx0, cy0 = X(117.62), Y(33.37)
for k in range(170):
    if k < 140: a = rng.uniform(0, 6.283); r = rng.uniform(.32, .75)
    else: a = rng.uniform(0, 6.283); r = rng.uniform(0, .1)
    fires.append((cx0 + r * math.cos(a), cy0 + r * math.sin(a) * .85))
fv, ff = [], []
for x, y in fires: ico(fv, ff, (x, y, zxy(x, y) + .0015), .0022)
fme = bpy.data.meshes.new('fires'); fme.from_pydata(fv, [], ff); fme.materials.append(m_fire)
fob = bpy.data.objects.new('fires', fme); sc.collection.objects.link(fob)
plights = []
for k in range(8):
    a = k / 8 * 6.283; x, y = cx0 + .5 * math.cos(a), cy0 + .45 * math.sin(a)
    ld = bpy.data.lights.new('pl%d' % k, 'POINT'); ld.color = (1, .55, .22); ld.shadow_soft_size = .05
    lo_ob = bpy.data.objects.new('pl%d' % k, ld); lo_ob.location = (x, y, zxy(x, y) + .05); sc.collection.objects.link(lo_ob); plights.append(lo_ob)

# ---------------------------------------------------------------- lights, world, camera, render settings
sun_d = bpy.data.lights.new('sun', 'SUN'); sun_d.angle = math.radians(1.5); sun = bpy.data.objects.new('sun', sun_d); sc.collection.objects.link(sun)
sun.rotation_euler = (math.radians(62), 0, math.radians(-35))
moon_d = bpy.data.lights.new('moon', 'SUN'); moon_d.color = (.55, .66, 1.0); moon = bpy.data.objects.new('moon', moon_d); sc.collection.objects.link(moon)
moon.rotation_euler = (math.radians(45), 0, math.radians(140))
wd = bpy.data.worlds.new('w'); wd.use_nodes = True; sc.world = wd; bg = wd.node_tree.nodes['Background']
cd = bpy.data.cameras.new('cam'); cd.lens = 32; cd.clip_start = .01; cd.clip_end = 600; cd.dof.use_dof = True
cam = bpy.data.objects.new('cam', cd); sc.collection.objects.link(cam); sc.camera = cam
r = sc.render; r.engine = 'CYCLES'; r.resolution_x = int(1920 * A.scale); r.resolution_y = int(1080 * A.scale); r.resolution_percentage = 100
r.use_persistent_data = True; r.image_settings.file_format = 'PNG'; r.film_transparent = False
cy = sc.cycles; cy.device = 'CPU'; cy.samples = A.samples; cy.use_adaptive_sampling = True; cy.adaptive_threshold = .025
cy.use_denoising = True; cy.max_bounces = 4; cy.diffuse_bounces = 2; cy.glossy_bounces = 2; cy.transmission_bounces = 2; cy.transparent_max_bounces = 4
cy.caustics_reflective = False; cy.caustics_refractive = False; cy.blur_glossy = 1.0
try: sc.view_settings.view_transform = 'AgX'; sc.view_settings.look = 'AgX - Medium High Contrast'
except Exception: pass
print('scene built in %.1fs' % (time.time() - T0), flush=True)

def lerp(a, b, f): return tuple(x + (y - x) * f for x, y in zip(a, b))
def apply(fr):
    sec = fr / FPS; t, pi, s = story_t(sec); nt_ = night(t)
    lo, la, d, ph, th = cam_params(sec)
    tgt = Vector((X(lo), Y(la), zat(lo, la)))
    cam.location = tgt + d * Vector((math.sin(ph) * math.sin(th), -math.sin(ph) * math.cos(th), math.cos(ph)))
    cam.rotation_euler = (tgt - cam.location).to_track_quat('-Z', 'Y').to_euler()
    cd.dof.focus_distance = (tgt - cam.location).length; cd.dof.aperture_fstop = .9 * (d / 4) ** .55
    sun_d.energy = 3.4 * (1 - nt_) + .02; sun_d.color = lerp((1, .9, .78), (.5, .6, 1), nt_); moon_d.energy = 1.3 * nt_
    skyc = lerp(hexc('#b4c2ce'), hexc('#101a30'), nt_)
    bg.inputs['Color'].default_value = (*skyc, 1); bg.inputs['Strength'].default_value = .9 - .45 * nt_
    for mr, em in HAZE:
        mr.inputs['From Min'].default_value = d * 1.25; mr.inputs['From Max'].default_value = d * 2.6 + 6
        em.inputs['Color'].default_value = (*skyc, 1); em.inputs['Strength'].default_value = .9 - .45 * nt_
    fire_on = ss(66, 68, t) * (1 - ss(79, 81, t))
    m_fire.node_tree.nodes['Principled BSDF'].inputs['Emission Strength'].default_value = 9 * fire_on
    fob.hide_render = fire_on < .01
    for pl in plights: pl.data.energy = 2.5 * fire_on; pl.hide_render = fire_on < .01
    labels = []
    for u in U:
        vis = visible(u, t); sd = side(u, t); e = u['e']
        a = at(u['k'], t); a2 = at(u['k'], t + .35); a1 = at(u['k'], t - .35)
        vx, vy = (a2[0] - a1[0]) * C, a2[1] - a1[1]
        if math.hypot(vx, vy) > 1e-4: u['head'] = math.atan2(vy, vx)
        elif 'head' not in u: u['head'] = 0.0 if u['side'] == 'han' else math.pi
        if 57 <= t <= 79 and u['id'] not in ('xyc', 'gy'):   # face the Chu camp / outward from it
            dx, dy = X(117.62) - X(a[0]), Y(33.37) - Y(a[1])
            if math.hypot(dx, dy) > .05: u['head'] = math.atan2(dy, dx)
            elif u['id'] == 'xy': u['head'] = math.pi
        x, y = X(a[0]), Y(a[1])
        sc_ = min(max((Vector((x, y, 0)) - cam.location).length / 3.0, 1.0), 9.0)
        foot = [zxy(x + dx * sc_ * .15, y + dy * sc_ * .15) for dx in (-1, 0, 1) for dy in (-1, 0, 1)]
        e.location = (x, y, max(foot) + .0005); e.rotation_euler = (0, 0, u['head']); e.scale = (sc_,) * 3
        for s_, (objs, fl) in u['parts'].items():
            on = vis and s_ == sd
            act = None
            for tmin, ob in objs:
                if tmin is None or t >= tmin: act = ob
            for tmin, ob in objs: ob.hide_render = not (on and ob is act)
            for o in fl: o.hide_render = not on
        u['trail'].hide_render = t < u['tspan'][0]
        u['trail'].data.bevel_depth = .0022 * min(max(d / 3.5, 1), 12)
        u['trail'].data.bevel_factor_end = min(max((t - u['tspan'][0]) / max(u['tspan'][1] - u['tspan'][0], 1e-3), 0), 1)
        u['trail'].material_slots[0].material = u['tmat'][sd]
        if vis: labels.append(('unit', u['sn'], sd, (x, y, e.location.z + .085 * sc_)))
    for (t0, t1, lo_, la_), ri in zip(EV, rings):
        on = t0 <= t <= t1; ri.hide_render = not on
        ph_ = (sec * .9) % 1; ri.scale = (d * (.065 + .035 * ph_),) * 3
    m_ring.node_tree.nodes['Principled BSDF'].inputs['Emission Strength'].default_value = 4 * (1 - ((sec * .9) % 1))
    for n_, lo_, la_ in PL: labels.append(('place', n_, '', (X(lo_), Y(la_), zat(lo_, la_) + .02 * min(max(d / 3, 1), 9))))
    for n_, lo_, la_ in RIVER_LABELS: labels.append(('river', n_, '', (X(lo_), Y(la_), zat(lo_, la_, wl) + .01)))
    return t, pi, s, labels

frames = [int(x) for x in A.frames.split(',')] if A.frames else [i for i in range(NF) if i % A.of == A.shard]
for fr in frames:
    t1 = time.time()
    t, pi, s, labels = apply(fr)
    r.filepath = os.path.join(A.out, 'f%04d.png' % fr)
    bpy.ops.render.render(write_still=True)
    out = []
    for kind, txt, sd, co in labels:
        v = world_to_camera_view(sc, cam, Vector(co))
        if v.z > 0 and -.02 < v.x < 1.02 and -.02 < v.y < 1.02: out.append(dict(k=kind, t=txt, s=sd, x=v.x, y=1 - v.y, z=v.z))
    json.dump(dict(fr=fr, t=t, phase=pi, ps=s, night=night(t), labels=out), open(os.path.join(A.out, 'f%04d.json' % fr), 'w'), ensure_ascii=False)
    print('frame %d  t=%.1f  %.1fs' % (fr, t, time.time() - t1), flush=True)
missing = [fr for fr in frames if not os.path.exists(os.path.join(A.out, 'f%04d.png' % fr))]
if missing: sys.exit('missing frames: %s' % missing[:10])
print('done in %.1fs' % (time.time() - T0))
