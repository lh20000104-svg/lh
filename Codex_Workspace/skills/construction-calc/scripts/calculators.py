#!/usr/bin/env python3
"""
施工计算脚本库
包含常用结构计算函数
"""

import math

# ============================================================
# 一、截面几何特性计算
# ============================================================

def rectangle_area(b, d):
    """矩形截面积"""
    return b * d

def rectangle_inertia(b, d):
    """矩形截面惯性矩 Ix = b*d^3/12"""
    return b * d**3 / 12

def rectangle_section_modulus(b, d):
    """矩形截面抵抗矩 S = b*d^2/6"""
    return b * d**2 / 6

def circle_area(d):
    """圆截面积"""
    return math.pi * d**2 / 4

def circle_inertia(d):
    """圆截面惯性矩"""
    return math.pi * d**4 / 64

# ============================================================
# 二、应力计算
# ============================================================

def bending_stress(M, y, I):
    """
    弯曲正应力 sigma = M*y/I
    
    参数:
        M: 弯矩 (N·mm)
        y: 计算点到中性轴距离 (mm)
        I: 惯性矩 (mm^4)
    返回:
        sigma: 应力 (MPa)
    """
    return M * y / I

def shear_stress(V, Q, I, b):
    """
    剪切应力 tau = V*Q/(I*b)
    
    参数:
        V: 剪力 (N)
        Q: 静矩 (mm^3)
        I: 惯性矩 (mm^4)
        b: 腹板厚度 (mm)
    返回:
        tau: 剪应力 (MPa)
    """
    return V * Q / (I * b)

def axial_stress(N, A):
    """
    轴向应力 sigma = N/A
    
    参数:
        N: 轴力 (N)
        A: 截面积 (mm^2)
    返回:
        sigma: 应力 (MPa)
    """
    return N / A

# ============================================================
# 三、挠度计算
# ============================================================

def deflection_simple_beam_uniform(q, L, E, I):
    """
    简支梁均布荷载最大挠度
    delta_max = 5*q*L^4/(384*E*I)
    
    参数:
        q: 均布荷载 (N/mm)
        L: 跨度 (mm)
        E: 弹性模量 (MPa)
        I: 惯性矩 (mm^4)
    返回:
        delta: 最大挠度 (mm)
    """
    return 5 * q * L**4 / (384 * E * I)

def deflection_simple_beam_point(P, L, E, I):
    """
    简支梁跨中集中荷载挠度
    delta = P*L^3/(48*E*I)
    
    参数:
        P: 集中荷载 (N)
        L: 跨度 (mm)
        E: 弹性模量 (MPa)
        I: 惯性矩 (mm^4)
    返回:
        delta: 跨中挠度 (mm)
    """
    return P * L**3 / (48 * E * I)

def deflection_cantilever_uniform(q, L, E, I):
    """
    悬臂梁均布荷载端部挠度
    delta = q*L^4/(8*E*I)
    """
    return q * L**4 / (8 * E * I)

# ============================================================
# 四、混凝土配筋计算
# ============================================================

def concrete_reinforcement_single(M, fy, fc, b, h0):
    """
    单筋矩形截面受弯承载力验算
    求解所需钢筋面积 As
    
    M <= fy * As * (h0 - fy*As/(2*fc*b))
    
    参数:
        M: 弯矩设计值 (N·mm)
        fy: 钢筋抗拉强度设计值 (MPa)
        fc: 混凝土抗压强度设计值 (MPa)
        b: 截面宽度 (mm)
        h0: 有效高度 (mm)
    返回:
        As: 所需受拉钢筋面积 (mm^2)
        alpha_s: 相对受压区高度系数
        xi: 相对受压区高度
    """
    # 忽略二次项的简化计算（适合正常使用）
    As = M / (fy * (h0 - 0.5 * M / (fc * b * h0)))
    
    # 精确迭代计算
    # 使用二分法求解
    a = fy**2 / (2 * fc * b)
    c = M / (fy * h0)
    
    # 简化: As = M / (fy * (h0 - 0.5 * As * fy / (fc * b)))
    # 迭代求解
    As = c * h0  # 初始估计
    for _ in range(100):
        As_new = M / (fy * (h0 - fy * As / (2 * fc * b)))
        if abs(As_new - As) < 0.01:
            break
        As = As_new
    
    # 验算
    gamma = h0 - fy * As / (2 * fc * b)
    M_calc = fy * As * gamma
    
    # 相对受压区高度
    rho = As / (b * h0)
    xi = rho * fy / fc
    
    # 检查是否超筋
    xi_b = 0.55  # HRB400钢筋的界限相对受压区高度
    if xi > xi_b:
        return None, xi, "超筋！需要增大截面或提高混凝土等级"
    
    return As, xi, "OK"

def concrete_shear_capacity(fc, b, h0, fyv, Asv, s):
    """
    矩形截面斜截面抗剪承载力
    
    V <= 0.7*ft*b*h0 + fyv*Asv/s*h0
    
    参数:
        fc: 混凝土抗压强度 (MPa)
        b: 截面宽度 (mm)
        h0: 有效高度 (mm)
        fyv: 箍筋抗拉强度 (MPa)
        Asv: 单肢箍筋面积 (mm^2)
        s: 箍筋间距 (mm)
    返回:
        Vc: 混凝土抗剪承载力 (N)
        Vsv: 箍筋抗剪承载力 (N)
        Vtotal: 总抗剪承载力 (N)
    """
    ft = 0.88 * 0.395 * fc**0.55 * (1 - 1.5 / fc)**0.45  # 混凝土抗拉强度近似
    if fc > 10:
        ft = 0.88 * 0.395 * fc**0.55 * (1 - 1.645 / fc)**0.45
    
    Vc = 0.7 * ft * b * h0 / 1000  # kN
    Vsv = fyv * Asv * h0 / s / 1000  # kN
    return Vc, Vsv, Vc + Vsv

# ============================================================
# 五、钢结构计算
# ============================================================

def slenderness_ratio(K, L, r):
    """
    构件长细比
    lambda = KL/r
    """
    return K * L / r

def axial_compression_stability(N, phi, f, A):
    """
    轴心受压构件稳定承载力
    N <= phi * f * A
    """
    return phi * f * A

def effective_length_fixed_pinned(K):
    """固定-铰接柱计算长度系数"""
    return 0.7

def effective_length_fixed_fixed(K):
    """固定-固定柱计算长度系数"""
    return 0.5

# ============================================================
# 六、施工荷载计算
# ============================================================

def formwork_load_self_weight(gamma_c, h):
    """
    模板自重荷载 (kN/m^2)
    钢筋混凝土自重 gamma_c ≈ 25 kN/m^3
    """
    return gamma_c * h / 1000  # h in mm

def formwork_load_live():
    """
    施工活荷载
    根据 JGJ 162-2008
    """
    return 2.5  # kN/m^2

def scaffold_stability(N, phi, f, A):
    """
    脚手架立杆稳定验算
    N <= phi * f * A
    """
    return phi * f * A

# ============================================================
# 七、结构可靠度
# ============================================================

def reliability_index(mu, sigma):
    """
    可靠度指标 beta = mu / sigma
    (简化形式，用于正态分布)
    """
    return mu / sigma

def failure_probability(beta):
    """
    失效概率 Pf = Phi(-beta)
    """
    from scipy.stats import norm
    return norm.cdf(-beta)

# ============================================================
# 主函数：演示计算
# ============================================================

if __name__ == "__main__":
    print("="*60)
    print("施工计算演示")
    print("="*60)
    
    # 例1: 矩形截面特性
    b, d = 300, 600  # mm
    print(f"\n【例1】矩形截面 {b}x{d}mm")
    A = rectangle_area(b, d)
    I = rectangle_inertia(b, d)
    S = rectangle_section_modulus(b, d)
    print(f"  面积 A = {A:.0f} mm²")
    print(f"  惯性矩 I = {I:.2e} mm⁴")
    print(f"  截面抵抗矩 S = {S:.2e} mm³")
    
    # 例2: 梁挠度计算
    print(f"\n【例2】简支梁挠度计算")
    q = 15 / 1000  # 15 kN/m = 0.015 N/mm
    L = 6000  # 6m = 6000mm
    E = 206000  # 钢筋弹性模量 MPa
    I = 1.08e8  # mm^4
    delta = deflection_simple_beam_uniform(q, L, E, I)
    print(f"  均布荷载 q = {q*1000:.1f} kN/m")
    print(f"  跨度 L = {L/1000:.1f} m")
    print(f"  最大挠度 δ = {delta:.2f} mm")
    print(f"  挠度限值 L/250 = {L/250:.1f} mm")
    print(f"  验算结果: {'通过' if delta < L/250 else '不通过'}")
    
    # 例3: 混凝土配筋
    print(f"\n【例3】混凝土梁配筋计算")
    M = 350e6  # 350 kN·m
    fy = 360  # HRB400
    fc = 14.3  # C30混凝土
    b = 300
    h0 = 560  # 考虑保护层
    result = concrete_reinforcement_single(M, fy, fc, b, h0)
    if result[0]:
        print(f"  所需钢筋面积 As = {result[0]:.0f} mm²")
        print(f"  相对受压区高度 ξ = {result[1]:.4f}")
    else:
        print(f"  {result[2]}")
    
    print("\n" + "="*60)