// Shared vertex helpers. Positions named *World are in shader world space (camera-relative safe).
const vec3 KEY_DIR = vec3(0.4465, 0.7661, 0.4624);
const vec3 FILL_DIR = vec3(-0.7714, 0.1908, 0.6071);
const vec3 COOL_RIM = vec3(-0.5997, 0.5563, -0.5753);
const vec3 WARM_RIM = vec3(0.6448, 0.6129, -0.4563);

// Output is display-referred: post-processing is off, so nothing downstream applies the transfer curve.
vec3 encode(vec3 c) { return pow(clamp(c, 0.0, 1.0), vec3(0.4545)); }

vec3 userWorld(vec3 p) { return (getUserWorldFromWorldMatrix() * vec4(p, 1.0)).xyz; }

vec4 petData(vec2 base, int channel) {
    return texelFetch(materialParams_petData, ivec2(base + 0.5) + ivec2(channel, 0), 0);
}

vec3 multiBounceAO(float ao, vec3 albedo) {
    vec3 a = 2.0404 * albedo - 0.3324;
    vec3 b = -4.7951 * albedo + 0.6417;
    vec3 c = 2.7552 * albedo + 0.6903;
    return max(vec3(ao), ((ao * a + b) * ao + c) * ao);
}

vec3 studioLight(vec3 p, vec3 N, vec3 albedo, float ao, float wrap) {
    float ndKey = clamp((dot(N, KEY_DIR) + wrap) / (1.0 + wrap), 0.0, 1.0);
    float ndFill = clamp((dot(N, FILL_DIR) + 0.36) / 1.36, 0.0, 1.0);
    float height = mix(0.76, 1.24, smoothstep(0.02, 0.92, p.y));
    vec3 hemi = mix(vec3(0.175, 0.118, 0.072), vec3(0.118, 0.145, 0.182) * height, 0.5 + 0.5 * N.y);
    vec3 direct = vec3(0.98, 0.935, 0.895) * ndKey * height
        + vec3(0.125, 0.152, 0.185) * ndFill
        + vec3(0.26, 0.285, 0.305) * max(0.0, dot(N, COOL_RIM))
        + vec3(0.25, 0.215, 0.165) * max(0.0, dot(N, WARM_RIM));
    vec3 mb = multiBounceAO(ao, albedo);
    return albedo * (hemi * mb + direct * mix(mb, vec3(1.0), 0.18)) * materialParams.moodTint;
}

float openMouth(vec4 emote) {
    return clamp(emote.g * materialParams.mouth.z + emote.a * materialParams.mouth.w, 0.0, 1.0);
}

// mouth = (hide resting smile, sad crease, open laugh, open ooh)
void applyMouth(vec4 clean, vec4 emote, inout vec3 col, inout float ao) {
    float erase = clamp(materialParams.mouth.x * clean.a * 2.2, 0.0, 1.0);
    float keep = clamp(emote.b * materialParams.mouth.y * 0.55, 0.0, 0.55);
    erase *= 1.0 - keep * 0.65;
    col = mix(col, clean.rgb * clean.rgb, erase);
    ao = mix(ao, max(ao, 0.95), erase);
    float crease = clamp(materialParams.mouth.y * emote.r * 1.55, 0.0, 1.0);
    col = mix(col, vec3(0.048, 0.014, 0.015), crease * 0.94);
    ao *= 1.0 - 0.68 * crease;
    float cavity = openMouth(emote);
    col = mix(col, vec3(0.175, 0.048, 0.062), smoothstep(0.04, 0.48, cavity) * 0.72);
    col = mix(col, vec3(0.042, 0.007, 0.014), smoothstep(0.28, 0.88, cavity) * 0.96);
    ao = clamp(ao * (1.0 - 0.76 * smoothstep(0.10, 0.85, cavity)), 0.14, 1.0);
}

vec3 applyBlush(vec3 rest, vec3 col) {
    float extra = max(0.0, materialParams.blush - 0.30);
    float cheek = length(vec2((abs(rest.x) - 0.127) / 0.048, (rest.y - 0.577) / 0.045));
    float mask = smoothstep(0.11, 0.18, rest.z) * (1.0 - smoothstep(0.65, 1.15, cheek));
    return mix(col, vec3(0.98, 0.19, 0.24), mask * min(0.55, extra * 1.1));
}

// Minimal-arc rotation taking unit a to unit b, applied to v. Carries the rest groom through skinning.
vec3 carry(vec3 v, vec3 a, vec3 b) {
    vec3 c = cross(a, b);
    float d = max(dot(a, b), -0.98);
    return v * d + cross(c, v) + c * (dot(c, v) / (1.0 + d));
}

// touchPos.w = press depth in metres, touchDir.w = brush strength.
vec3 fingerPress(vec3 p, vec3 N) {
    float depth = 0.0;
    for (int i = 0; i < 2; i++) {
        vec3 d = p - materialParams.touchPos[i].xyz;
        depth += exp(-dot(d, d) / 0.0072) * materialParams.touchPos[i].w;
    }
    return -N * depth;
}

vec3 brushBend(vec3 p) {
    vec3 bend = vec3(0.0);
    for (int i = 0; i < 6; i++) {
        vec3 d = p - materialParams.touchPos[i].xyz;
        bend += materialParams.touchDir[i].xyz * (materialParams.touchDir[i].w * exp(-dot(d, d) / 0.0062));
    }
    return bend;
}

// Height h along a combed hair of length len; also returns nothing but the offset from the root.
vec3 hairOffset(vec3 root, vec3 N, vec3 flow, float len, float lift, float h) {
    float phase = dot(root, materialParams.wind.xyz) * 5.2 + root.y * 2.4;
    float t = materialParams.time;
    float gust = 0.52 + 0.31 * sin(t * 2.25 - phase) + 0.17 * sin(t * 4.7 - phase * 1.6);
    vec3 bend = materialParams.wind.xyz * (gust * materialParams.wind.w) + materialParams.inertia + brushBend(root) * 0.030;
    bend -= N * min(0.0, dot(N, bend));
    return N * (lift * (1.33 * h - 0.76 * h * h)) * len
        + flow * (0.53 * h + 0.35 * h * h) * len
        + bend * (min(1.0, len * 36.0) * h * h);
}
