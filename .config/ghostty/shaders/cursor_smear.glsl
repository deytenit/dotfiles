// Rainby-adaptive damped cursor smear shader for Ghostty 1.4.0+.
// Uses iCurrentCursorColor so both Rainby Dark and Rainby Light work automatically.

const float DURATION = 0.18;
const float TRAIL_OPACITY = 0.72;

vec2 normalizePos(vec2 value, float isPosition) {
    return (value * 2.0 - (iResolution.xy * isPosition)) / iResolution.y;
}

float sdBox(vec2 p, vec2 b) {
    vec2 d = abs(p) - b;
    return length(max(d, 0.0)) + min(max(d.x, d.y), 0.0);
}

float sdQuad(vec2 p, vec2 v0, vec2 v1, vec2 v2, vec2 v3) {
    vec2 v[4] = vec2[4](v0, v1, v2, v3);
    float d = dot(p - v[0], p - v[0]);
    float s = 1.0;
    for (int i = 0, j = 3; i < 4; j = i, i++) {
        vec2 e = v[j] - v[i];
        vec2 w = p - v[i];
        vec2 b = w - e * clamp(dot(w, e) / max(dot(e, e), 1e-8), 0.0, 1.0);
        d = min(d, dot(b, b));
        bvec3 cond = bvec3(p.y >= v[i].y, p.y < v[j].y, e.x * w.y > e.y * w.x);
        if (all(cond) || all(not(cond))) {
            s *= -1.0;
        }
    }
    return s * sqrt(d);
}

float easeOutCubic(float t) {
    float inv = 1.0 - t;
    return 1.0 - inv * inv * inv;
}

void mainImage(out vec4 fragColor, in vec2 fragCoord) {
    vec2 uv = fragCoord / iResolution.xy;
    vec4 baseColor = texture(iChannel0, uv);

    if (iFocus <= 0) {
        fragColor = baseColor;
        return;
    }

    float elapsed = iTime - iTimeCursorChange;
    if (elapsed < 0.0 || elapsed >= DURATION) {
        fragColor = baseColor;
        return;
    }

    if (iCurrentCursor.z <= 0.0 || iCurrentCursor.w <= 0.0 ||
        iPreviousCursor.z <= 0.0 || iPreviousCursor.w <= 0.0) {
        fragColor = baseColor;
        return;
    }

    vec2 currCenterPx = vec2(
        iCurrentCursor.x + iCurrentCursor.z * 0.5,
        iCurrentCursor.y - iCurrentCursor.w * 0.5
    );
    vec2 prevCenterPx = vec2(
        iPreviousCursor.x + iPreviousCursor.z * 0.5,
        iPreviousCursor.y - iPreviousCursor.w * 0.5
    );

    if (distance(currCenterPx, prevCenterPx) < 1.0) {
        fragColor = baseColor;
        return;
    }

    vec2 p = normalizePos(fragCoord, 1.0);
    vec2 currCenter = normalizePos(currCenterPx, 1.0);
    vec2 prevCenter = normalizePos(prevCenterPx, 1.0);
    vec2 currHalf = normalizePos(iCurrentCursor.zw * 0.5, 0.0);
    vec2 prevHalf = normalizePos(iPreviousCursor.zw * 0.5, 0.0);

    float progress = clamp(elapsed / DURATION, 0.0, 1.0);
    float eased = easeOutCubic(progress);

    vec2 trailCenter = mix(prevCenter, currCenter, eased);
    vec2 trailHalf = mix(prevHalf, currHalf, eased);

    vec2 delta = currCenter - prevCenter;
    float sx = (delta.x >= 0.0) ? 1.0 : -1.0;
    float sy = (delta.y >= 0.0) ? 1.0 : -1.0;

    vec2 a1 = currCenter + vec2(-sx * currHalf.x,  sy * currHalf.y);
    vec2 a2 = currCenter + vec2( sx * currHalf.x, -sy * currHalf.y);
    vec2 b1 = trailCenter + vec2(-sx * trailHalf.x,  sy * trailHalf.y);
    vec2 b2 = trailCenter + vec2( sx * trailHalf.x, -sy * trailHalf.y);

    float sdfCurr = sdBox(p - currCenter, currHalf);
    float sdfTrailBox = sdBox(p - trailCenter, trailHalf);
    float sdfQuad = sdQuad(p, a1, a2, b2, b1);
    float sdfTrail = min(sdfQuad, min(sdfCurr, sdfTrailBox));

    float aa = 2.0 / iResolution.y;
    float trailMask = 1.0 - smoothstep(0.0, aa, sdfTrail);
    float outsideCurr = smoothstep(-aa * 0.5, aa * 0.5, sdfCurr);

    vec2 headToTailVec = trailCenter - currCenter;
    float spanSq = max(dot(headToTailVec, headToTailVec), 1e-6);
    float alongTrail = clamp(dot(p - currCenter, headToTailVec) / spanSq, 0.0, 1.0);
    float spatialFade = mix(1.0, 0.25, alongTrail);

    float temporalFade = 1.0 - eased;
    float srcA = clamp(
        trailMask * outsideCurr * temporalFade * spatialFade * TRAIL_OPACITY * iCurrentCursorColor.a,
        0.0,
        1.0
    );

    vec3 srcRgb = iCurrentCursorColor.rgb * srcA;
    fragColor = vec4(
        srcRgb + baseColor.rgb * (1.0 - srcA),
        srcA + baseColor.a * (1.0 - srcA)
    );
}
