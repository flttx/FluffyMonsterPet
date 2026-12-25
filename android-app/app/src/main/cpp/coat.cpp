// Per-frame solver for the pet's surface. See Coat.kt for the data contract.
#include <jni.h>
#include <algorithm>
#include <cmath>
#include <condition_variable>
#include <cstdint>
#include <cstring>
#include <mutex>
#include <thread>
#include <vector>

namespace {

constexpr int BODY_STRIDE = 20;
constexpr int FUR_STRIDE = 44;
constexpr int CHUNKS = 4;

uint8_t GAMMA[4096];

template <typename T> const T* at(const void* p) { return static_cast<const T*>(p); }
inline float min(float a, float b) { return a < b ? a : b; }
inline float max(float a, float b) { return a > b ? a : b; }
inline float clamp01(float x) { return min(1.0f, max(0.0f, x)); }
inline void putf(uint8_t* p, float v) { memcpy(p, &v, 4); }
inline void puti(uint8_t* p, uint32_t v) { memcpy(p, &v, 4); }
inline uint32_t byte(float x) { return static_cast<uint32_t>(static_cast<int>(x * 127.0f)) & 255u; }
inline uint32_t encode(float x) { return GAMMA[static_cast<int>(clamp01(x) * 4095.0f)]; }
inline uint32_t pack(float r, float g, float b, float a) {
    return encode(r) | encode(g) << 8 | encode(b) << 16 | static_cast<uint32_t>(clamp01(a) * 255.0f) << 24;
}
inline float smooth(float a, float b, float x) {
    float u = clamp01((x - a) / (b - a));
    return u * u * (3.0f - 2.0f * u);
}
// Parabolic sine, within 0.06 of the real one: plenty for wind.
inline float fastSin(float x) {
    x = x * 0.15915494f + 0.5f;
    x = (x - floorf(x)) - 0.5f;
    return x * (8.0f - 16.0f * fabsf(x));
}

// One channel of diffuse: floor and sky ambient under coloured multi-bounce occlusion, plus direct light.
inline float shade(float albedo, float ground, float sky, float up, float ao, float direct) {
    float a = 2.0404f * albedo - 0.3324f;
    float b = -4.7951f * albedo + 0.6417f;
    float c = 2.7552f * albedo + 0.6903f;
    float mb = max(ao, ((ao * a + b) * ao + c) * ao);
    return albedo * ((ground + (sky - ground) * up) * mb + direct * (mb + (1.0f - mb) * 0.18f));
}

struct Coat {
    int count = 0, furry = 0;
    const float *mp = nullptr, *mn = nullptr, *rest = nullptr, *flow = nullptr, *dye = nullptr;
    const float *fur = nullptr, *clean = nullptr, *emote = nullptr;
    const uint8_t *jointIds = nullptr, *weights = nullptr;
    float* world = nullptr;
    // Frame inputs
    const float *pal = nullptr, *tp = nullptr, *td = nullptr, *mouth = nullptr, *tint = nullptr, *eye = nullptr, *inertia = nullptr;
    float blush = 0, time = 0, windX = 0, windZ = 0, wind = 0, length = 1;
    uint8_t *body = nullptr, *hair = nullptr;

    std::vector<std::thread> pool;
    std::mutex lock;
    std::condition_variable wake, done;
    int generation = 0, pending = 0;
    bool quit = false;

    void start() {
        for (int i = 0; i < 4096; i++) GAMMA[i] = static_cast<uint8_t>(powf(i / 4095.0f, 1.0f / 2.2f) * 255.0f + 0.5f);
        for (int w = 0; w < CHUNKS - 1; w++) pool.emplace_back([this, w] {
            int seen = 0;
            for (;;) {
                {
                    std::unique_lock<std::mutex> l(lock);
                    wake.wait(l, [&] { return quit || generation != seen; });
                    if (quit) return;
                    seen = generation;
                }
                chunk(w);
                std::lock_guard<std::mutex> l(lock);
                if (--pending == 0) done.notify_one();
            }
        });
    }

    void chunk(int w) { range(count * w / CHUNKS, count * (w + 1) / CHUNKS); }

    void solve() {
        {
            std::lock_guard<std::mutex> l(lock);
            pending = CHUNKS - 1;
            generation++;
        }
        wake.notify_all();
        chunk(CHUNKS - 1);
        std::unique_lock<std::mutex> l(lock);
        done.wait(l, [&] { return pending == 0; });
    }

    ~Coat() {
        {
            std::lock_guard<std::mutex> l(lock);
            quit = true;
        }
        wake.notify_all();
        for (auto& t : pool) t.join();
    }

    void range(int from, int to) {
        const float hide = mouth[0], sad = mouth[1], laugh = mouth[2], ooh = mouth[3];
        const float extraBlush = max(0.0f, blush - 0.30f);
        for (int v = from; v < to; v++) {
            const int v3 = v * 3, v4 = v * 4;
            // Skin
            float m0 = 0.0f; float m1 = 0.0f; float m2 = 0.0f; float m4 = 0.0f; float m5 = 0.0f; float m6 = 0.0f;
            float m8 = 0.0f; float m9 = 0.0f; float m10 = 0.0f; float m12 = 0.0f; float m13 = 0.0f; float m14 = 0.0f;
            for (int k = 0; k <= 3; k++) {
                float w = weights[v4 + k] * (1.0f / 255.0f);
                if (w == 0.0f) break;
                int o = jointIds[v4 + k] * 16;
                m0 += w * pal[o]; m1 += w * pal[o + 1]; m2 += w * pal[o + 2];
                m4 += w * pal[o + 4]; m5 += w * pal[o + 5]; m6 += w * pal[o + 6];
                m8 += w * pal[o + 8]; m9 += w * pal[o + 9]; m10 += w * pal[o + 10];
                m12 += w * pal[o + 12]; m13 += w * pal[o + 13]; m14 += w * pal[o + 14];
            }
            float x0 = mp[v3]; float y0 = mp[v3 + 1]; float z0 = mp[v3 + 2];
            float x = m0 * x0 + m4 * y0 + m8 * z0 + m12;
            float y = m1 * x0 + m5 * y0 + m9 * z0 + m13;
            float z = m2 * x0 + m6 * y0 + m10 * z0 + m14;
            float a = mn[v3]; float b = mn[v3 + 1]; float c = mn[v3 + 2];
            float nx = m0 * a + m4 * b + m8 * c; float ny = m1 * a + m5 * b + m9 * c; float nz = m2 * a + m6 * b + m10 * c;
            float nl = 1.0f / sqrtf(nx * nx + ny * ny + nz * nz + 1e-12f);
            nx *= nl; ny *= nl; nz *= nl;

            // Fingers: 0-1 dent the body, all six comb the fur.
            float bx = 0.0f; float by = 0.0f; float bz = 0.0f; float dent = 0.0f;
            for (int i = 0; i <= 5; i++) {
                int o = i * 4;
                float s = td[o + 3]; float depth = tp[o + 3];
                if (s < 0.01f && depth < 1e-4f) continue;
                float dx = x - tp[o]; float dy = y - tp[o + 1]; float dz = z - tp[o + 2];
                float u = 1.0f - (dx * dx + dy * dy + dz * dz) * (1.0f / 0.0230f);
                if (u <= 0.0f) continue;
                float k = u * u * u;
                dent += depth * k;
                float g = s * k;
                bx += td[o] * g; by += td[o + 1] * g; bz += td[o + 2] * g;
            }
            x -= nx * dent; y -= ny * dent; z -= nz * dent;
            world[v3] = x; world[v3 + 1] = y; world[v3 + 2] = z;

            // Mouth paint and blush, in linear light
            float r = dye[v3]; float g = dye[v3 + 1]; float bl = dye[v3 + 2];
            float ao = max(fur[v4 + 1], 0.22f);
            float ca = clean[v4 + 3];
            float cavity = 0.0f;
            if (ca > 0.002f || emote[v4] + emote[v4 + 1] + emote[v4 + 2] + emote[v4 + 3] > 0.002f) {
                float erase = min(1.0f, hide * ca * 2.2f);
                erase *= 1.0f - min(0.55f, emote[v4 + 2] * sad * 0.55f) * 0.65f;
                r += (clean[v4] - r) * erase; g += (clean[v4 + 1] - g) * erase; bl += (clean[v4 + 2] - bl) * erase;
                ao += (max(ao, 0.95f) - ao) * erase;
                float crease = min(1.0f, sad * emote[v4] * 1.55f);
                r += (0.048f - r) * crease * 0.94f; g += (0.014f - g) * crease * 0.94f; bl += (0.015f - bl) * crease * 0.94f;
                ao *= 1.0f - 0.68f * crease;
                cavity = clamp01(emote[v4 + 1] * laugh + emote[v4 + 3] * ooh);
                float rim = smooth(0.04f, 0.48f, cavity) * 0.72f;
                r += (0.175f - r) * rim; g += (0.048f - g) * rim; bl += (0.062f - bl) * rim;
                float deep = smooth(0.28f, 0.88f, cavity) * 0.96f;
                r += (0.042f - r) * deep; g += (0.007f - g) * deep; bl += (0.014f - bl) * deep;
                ao = min(1.0f, max(0.14f, ao * (1.0f - 0.76f * smooth(0.10f, 0.85f, cavity))));
            }
            if (extraBlush > 0.0f && rest[v3 + 2] > 0.11f) {
                float qx = (fabsf(rest[v3]) - 0.127f) / 0.048f; float qy = (rest[v3 + 1] - 0.577f) / 0.045f;
                float q = sqrtf(qx * qx + qy * qy);
                if (q < 1.15f) {
                    float k = smooth(0.11f, 0.18f, rest[v3 + 2]) * (1.0f - smooth(0.65f, 1.15f, q)) * min(0.55f, extraBlush * 1.1f);
                    r += (0.98f - r) * k; g += (0.19f - g) * k; bl += (0.24f - bl) * k;
                }
            }

            // Studio light
            float key = nx * 0.4465f + ny * 0.7661f + nz * 0.4624f;
            float fill = max(0.0f, (nx * -0.7714f + ny * 0.1908f + nz * 0.6071f + 0.36f) / 1.36f);
            float cool = max(0.0f, nx * -0.5997f + ny * 0.5563f + nz * -0.5753f);
            float warm = max(0.0f, nx * 0.6448f + ny * 0.6129f + nz * -0.4563f);
            float hf = 0.76f + 0.48f * smooth(0.02f, 0.92f, y);
            float up = 0.5f + 0.5f * ny;
            float vx = eye[0] - x; float vy = eye[1] - y; float vz = eye[2] - z;
            float vl = 1.0f / sqrtf(vx * vx + vy * vy + vz * vz);
            vx *= vl; vy *= vl; vz *= vl;
            float ndv = clamp01(nx * vx + ny * vy + nz * vz);
            float graze = (1.0f - ndv) * (1.0f - ndv);

            float furLen = fur[v4];
            float smile = smooth(0.48f, 0.88f, ca) * (1.0f - hide);
            float hidden = furLen * (1.0f - 0.88f * smile) * (1.0f - smooth(0.15f, 0.65f, cavity));
            float wrap = 0.20f + 0.10f * smooth(0.02f, 0.20f, hidden);
            float kd = max(0.0f, (key + wrap) / (1.0f + wrap)) * hf;
            float bed = 1.0f - 0.38f * smooth(0.015f, 0.22f, hidden);
            float bare = 1.0f - smooth(0.02f, 0.18f, furLen);
            float sheen = graze * bare * 0.20f * ao;
            uint8_t* o = body + v * BODY_STRIDE;
            putf(o + 0, x); putf(o + 4, y); putf(o + 8, z);
            puti(o + 12, pack(
                (shade(r, 0.175f, 0.118f * hf, up, ao, 0.98f * kd + 0.125f * fill + 0.26f * cool + 0.25f * warm) * bed + (r * 0.45f + 0.16f) * sheen) * tint[0],
                (shade(g, 0.118f, 0.145f * hf, up, ao, 0.935f * kd + 0.152f * fill + 0.285f * cool + 0.215f * warm) * bed + (g * 0.45f + 0.16f) * sheen) * tint[1],
                (shade(bl, 0.072f, 0.182f * hf, up, ao, 0.895f * kd + 0.185f * fill + 0.305f * cool + 0.165f * warm) * bed + (bl * 0.45f + 0.16f) * sheen) * tint[2],
                bare * (1.0f - smooth(0.32f, 0.85f, cavity)) * (0.42f - 0.36f * smooth(0.20f, 0.88f, fur[v4 + 3])) * ao * 2.0f
            ));
            puti(o + 16, (byte(nx)) | (byte(ny) << 8) | (byte(nz) << 16));
            if (v >= furry) continue;

            // Fur: comb direction follows the skin; every strand height is a quadratic in h.
            float f0 = flow[v3]; float f1 = flow[v3 + 1]; float f2 = flow[v3 + 2];
            float fx = m0 * f0 + m4 * f1 + m8 * f2; float fy = m1 * f0 + m5 * f1 + m9 * f2; float fz = m2 * f0 + m6 * f1 + m10 * f2;
            float fl = 1.0f / sqrtf(fx * fx + fy * fy + fz * fz + 1e-12f);
            fx *= fl; fy *= fl; fz *= fl;
            float len = furLen * 0.060f * length * (1.0f - smooth(0.12f, 0.58f, cavity)) * (1.0f - 0.88f * smile);
            float lift = fur[v4 + 2] * 1.16f;
            float phase = (x * windX + y * 0.1f + z * windZ) * 5.2f + y * 2.4f;
            float gust = (0.52f + 0.31f * fastSin(time * 2.25f - phase) + 0.17f * fastSin(time * 4.7f - phase * 1.6f)) * wind;
            float ex = windX * gust + inertia[0] + bx * 0.030f;
            float ey = 0.1f * gust + inertia[1] + by * 0.030f;
            float ez = windZ * gust + inertia[2] + bz * 0.030f;
            float into = min(0.0f, nx * ex + ny * ey + nz * ez);
            float reach = min(1.0f, len * 36.0f);
            ex = (ex - nx * into) * reach; ey = (ey - ny * into) * reach; ez = (ez - nz * into) * reach;
            float n1 = 1.33f * lift * len; float n2 = -0.76f * lift * len; float c1 = 0.53f * len; float c2 = 0.35f * len;
            uint8_t* p = hair + v * FUR_STRIDE;
            putf(p + 0, x); putf(p + 4, y); putf(p + 8, z);
            putf(p + 12, nx * n1 + fx * c1); putf(p + 16, ny * n1 + fy * c1); putf(p + 20, nz * n1 + fz * c1);
            putf(p + 24, nx * n2 + fx * c2 + ex); putf(p + 28, ny * n2 + fy * c2 + ey); putf(p + 32, nz * n2 + fz * c2 + ez);

            float kf = max(0.0f, (key + 0.26f) / 1.26f) * hf;
            float dr = 0.98f * kf + 0.125f * fill + 0.26f * cool + 0.25f * warm;
            float dg = 0.935f * kf + 0.152f * fill + 0.285f * cool + 0.215f * warm;
            float db = 0.895f * kf + 0.185f * fill + 0.305f * cool + 0.165f * warm;
            float aoRoot = ao * 0.74f; float aoTip = ao + (1.0f - ao) * 0.42f;
            float alpha = smooth(0.0004f, 0.0016f, len);
            // Kajiya-Kay style satin along the tip tangent, plus the backlit plush halo.
            float tx = fx * 1.23f - nx * 0.19f * lift; float ty = fy * 1.23f - ny * 0.19f * lift; float tz = fz * 1.23f - nz * 0.19f * lift;
            float tl = 1.0f / sqrtf(tx * tx + ty * ty + tz * tz); tx *= tl; ty *= tl; tz *= tl;
            float hx = vx + 0.4465f; float hy = vy + 0.7661f; float hz = vz + 0.4624f;
            float hl = 1.0f / sqrtf(hx * hx + hy * hy + hz * hz); hx *= hl; hy *= hl; hz *= hl;
            float th = tx * hx + ty * hy + tz * hz;
            float s2 = 1.0f - th * th;
            float satin = s2 * s2 * s2 * s2 * s2 * s2 * smooth(-0.25f, 0.45f, key) * (ao + (1.0f - ao) * 0.45f);
            float hc = 0.30f * smooth(-0.2f, 0.75f, cool) + graze * 0.35f * cool;
            float hw = 0.30f * smooth(-0.2f, 0.75f, warm) + graze * 0.35f * warm;
            float hk = max(0.0f, key) * graze;
            float haloAo = ao + (1.0f - ao) * 0.55f;
            puti(p + 36, pack(
                shade(r, 0.175f, 0.118f * hf, up, aoRoot, dr) * 0.50f * tint[0],
                shade(g, 0.118f, 0.145f * hf, up, aoRoot, dg) * 0.50f * tint[1],
                shade(bl, 0.072f, 0.182f * hf, up, aoRoot, db) * 0.50f * tint[2], alpha
            ));
            puti(p + 40, pack(
                (shade(r, 0.175f, 0.118f * hf, up, aoTip, dr) * 1.30f + satin * (0.040f + r * 0.15f) + (r * 0.64f + 0.36f) * (0.32f * hc + 0.34f * hw + 0.24f * hk) * haloAo) * tint[0],
                (shade(g, 0.118f, 0.145f * hf, up, aoTip, dg) * 1.30f + satin * (0.040f + g * 0.15f) + (g * 0.64f + 0.36f) * (0.36f * hc + 0.30f * hw + 0.22f * hk) * haloAo) * tint[1],
                (shade(bl, 0.072f, 0.182f * hf, up, aoTip, db) * 1.30f + satin * (0.040f + bl * 0.15f) + (bl * 0.64f + 0.36f) * (0.39f * hc + 0.22f * hw + 0.19f * hk) * haloAo) * tint[2], 1.0f
            ));
        }
    }
};

}  // namespace

#define JNI(ret, name) extern "C" JNIEXPORT ret JNICALL Java_com_fluffymonster_pet_engine_Coat_##name

JNI(jlong, create)(JNIEnv* env, jobject, jint count, jint furry, jobjectArray buffers) {
    auto* c = new Coat();
    c->count = count;
    c->furry = furry;
    void* p[11];
    for (int i = 0; i < 11; i++) p[i] = env->GetDirectBufferAddress(env->GetObjectArrayElement(buffers, i));
    c->mp = at<float>(p[0]); c->mn = at<float>(p[1]); c->rest = at<float>(p[2]); c->flow = at<float>(p[3]);
    c->dye = at<float>(p[4]); c->fur = at<float>(p[5]); c->clean = at<float>(p[6]); c->emote = at<float>(p[7]);
    c->jointIds = at<uint8_t>(p[8]); c->weights = at<uint8_t>(p[9]); c->world = static_cast<float*>(p[10]);
    c->start();
    return reinterpret_cast<jlong>(c);
}

// frame: palette[joints*16] then touchPos[24] touchDir[24] mouth[4] tint[3] eye[3] inertia[3] blush time windX windZ wind length
JNI(void, solve)(JNIEnv* env, jobject, jlong handle, jobject frame, jint joints, jobject body, jobject hair) {
    auto* c = reinterpret_cast<Coat*>(handle);
    const float* f = at<float>(env->GetDirectBufferAddress(frame));
    c->pal = f; f += joints * 16;
    c->tp = f; c->td = f + 24; c->mouth = f + 48; c->tint = f + 52; c->eye = f + 55; c->inertia = f + 58;
    c->blush = f[61]; c->time = f[62]; c->windX = f[63]; c->windZ = f[64]; c->wind = f[65]; c->length = f[66];
    c->body = static_cast<uint8_t*>(env->GetDirectBufferAddress(body));
    c->hair = static_cast<uint8_t*>(env->GetDirectBufferAddress(hair));
    c->solve();
}

JNI(void, destroy)(JNIEnv*, jobject, jlong handle) { delete reinterpret_cast<Coat*>(handle); }
