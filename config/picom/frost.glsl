#version 330
// Frosted glass over a window while its program starts (xm-loading).
// Every window is drawn through this shader (picom.conf: window-shader-fg);
// at normal opacity it is picom's default drawing. The frost amount travels
// in the window's opacity, the one window property picom follows live:
//   1.0          a normal window
//   0.90 - 0.99  full frost ... none, opaque (xm-loading steps it to 0.99
//                once the program is done drawing, then removes it): the
//                program shows blurred through a light tint
//   0.896        plain frost, nothing of the program (xmonad sets it on a new
//                window; xm-loading steps it to 0.90 once the program has
//                drawn the whole window: its first drawing can be at another
//                size, and blurred that was a jerky zoom)
// (No frost on closing: picom can't tell a program hiding its window to
// close from xmonad hiding it for a workspace switch, and GTK programs
// hide before they close, so it would animate every workspace switch.)
in vec2 texcoord;
uniform sampler2D tex;
uniform float opacity;
vec4 default_post_processing(vec4 c);

const float FULL = 0.90, NONE = 0.99;      // the opacity band that means frost
const float COVER = 0.896;                 // plain frost, just below it
const float RADIUS = 14.0;                 // blur reach in pixels at full frost
const vec3 TINT = vec3(0.96, 0.95, 0.98);  // light frost, the theme's lavender white
const float TINT_MAX = 0.35;               // how much tint at full frost

// The window blurred over RADIUS * f pixels (7x7 gaussian samples), on the tint.
vec3 frosted(vec2 size, float f) {
    float step = RADIUS * f / 3.0;
    vec4 sum = vec4(0.0);
    float total = 0.0;
    for (int i = -3; i <= 3; i++) {
        for (int j = -3; j <= 3; j++) {
            float w = exp(-float(i * i + j * j) / 4.5);
            vec2 at = clamp(texcoord + vec2(i, j) * step, vec2(0.5), size - 0.5);
            sum += w * texture2D(tex, at / size, 0);
            total += w;
        }
    }
    vec4 c = sum / total;                     // premultiplied: unpainted parts are clear
    vec3 rgb = c.rgb + (1.0 - c.a) * TINT;    // nothing drawn yet: plain frost
    return mix(rgb, TINT, TINT_MAX * f);
}

vec4 window_shader() {
    vec2 size = textureSize(tex, 0);
    if (opacity >= FULL - 0.005 && opacity <= NONE + 0.005) {   // frosting
        float f = clamp((NONE - opacity) / (NONE - FULL), 0.0, 1.0);
        float cover = clamp((FULL - opacity) / (FULL - COVER), 0.0, 1.0);
        return vec4(mix(frosted(size, f), TINT, cover), 1.0);
    }
    return default_post_processing(texture2D(tex, texcoord / size, 0));   // as picom draws
}
