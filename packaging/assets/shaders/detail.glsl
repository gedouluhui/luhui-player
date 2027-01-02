//!HOOK MAIN
//!BIND HOOKED
//!DESC LuHui Bilateral Detail Enhance (Natural)

// LuHui 原创 GLSL（GPL-3.0）：双边引导（bilateral-guided）亮度细节增强。
// 只在亮度相近的邻域内求加权均值，跨边缘样本不参与均值 ⇒ 提细节不拉亮边光晕；
// 平坦区残余信号接近 0 ⇒ 不明显放大底噪。修正量加回 RGB 三通道保持色相，软饱和限幅防高光硬切。
// 参数：SIGMA=0.035（边缘保持宽度），STRENGTH=0.65（细节增益）。

float lu_luma(vec3 c) {
    return dot(c, vec3(0.2126, 0.7152, 0.0722));
}

vec4 hook() {
    vec4 c0 = HOOKED_tex(HOOKED_pos);
    float y0 = lu_luma(c0.rgb);
    const float inv_s = -1.0 / (2.0 * 0.035 * 0.035);
    float ws = 0.0;
    float acc = 0.0;
    for (int dy = -1; dy <= 1; dy++) {
        for (int dx = -1; dx <= 1; dx++) {
            vec2 off = vec2(float(dx), float(dy));
            float yn = lu_luma(HOOKED_texOff(off).rgb);
            float d = yn - y0;
            float w = exp(d * d * inv_s);
            acc += yn * w;
            ws += w;
        }
    }
    float avg = acc / max(ws, 1e-5);
    float delta = (y0 - avg) * 0.65;
    delta = delta / (1.0 + abs(delta) * 5.0);
    return vec4(clamp(c0.rgb + vec3(delta), 0.0, 1.0), c0.a);
}
