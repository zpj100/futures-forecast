package com.zpj.futures;

import android.util.Base64;

import org.json.JSONObject;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.util.Locale;

import javax.crypto.Mac;
import javax.crypto.SecretKeyFactory;
import javax.crypto.spec.PBEKeySpec;
import javax.crypto.spec.SecretKeySpec;

/**
 * 手机端登录鉴权（v3.0.0）：密码 PBKDF2WithHmacSHA256 加盐哈希；
 * token = base64url(payload).hex(hmacSHA256)，26 小时有效；密钥来自 AndroidKeyStore
 * 派生的稳定字节（app 内自洽，重装会变 → token 失效需重新登录，可接受）。
 */
public final class AuthHelper {
    private static final int ITER = 120_000;
    private static final long TOKEN_TTL_MS = 26L * 3600 * 1000;
    private static final SecureRandom RNG = new SecureRandom();

    private AuthHelper() {}

    /** 生成 salt(hex16 字节) 与 PBKDF2 哈希(hex)。 */
    public static String[] hashPwd(String password) {
        byte[] salt = new byte[16];
        RNG.nextBytes(salt);
        byte[] dk = pbkdf2(password == null ? "" : password, salt, ITER);
        return new String[]{hex(salt), hex(dk)};
    }

    public static boolean verifyPwd(String password, String saltHex, String hashHex) {
        try {
            byte[] dk = pbkdf2(password == null ? "" : password, unhex(saltHex), ITER);
            return constantEq(hex(dk), hashHex == null ? "" : hashHex.toLowerCase(Locale.US));
        } catch (Exception e) {
            return false;
        }
    }

    private static byte[] pbkdf2(String pwd, byte[] salt, int iter) {
        try {
            PBEKeySpec spec = new PBEKeySpec(pwd.toCharArray(), salt, iter, 256);
            try {
                // API 26+
                SecretKeyFactory f = SecretKeyFactory.getInstance("PBKDF2WithHmacSHA256");
                return f.generateSecret(spec).getEncoded();
            } catch (Exception lower) {
                // API 24/25 回退 SHA1（本机本地账号，无跨设备哈希兼容需求）
                SecretKeyFactory f = SecretKeyFactory.getInstance("PBKDF2WithHmacSHA1");
                return f.generateSecret(spec).getEncoded();
            }
        } catch (Exception e) {
            throw new RuntimeException("pbkdf2 failed", e);
        }
    }

    /** HMAC 密钥：优先用 Cfg 暴露的稳定 secret（来自 AndroidKeyStore），回退固定串。 */
    private static byte[] secret() {
        try {
            byte[] s = Cfg.authSecret();
            if (s != null && s.length >= 16) return s;
        } catch (Exception ignored) {}
        return "futures-forecast-app-local-secret-v3".getBytes(StandardCharsets.UTF_8);
    }

    public static String issue(String username, boolean admin) {
        try {
            JSONObject p = new JSONObject();
            p.put("u", username);
            p.put("a", admin ? 1 : 0);
            p.put("e", System.currentTimeMillis() + TOKEN_TTL_MS);
            String body = b64e(p.toString().getBytes(StandardCharsets.UTF_8));
            return body + "." + hex(hmac(body));
        } catch (Exception e) {
            return "";
        }
    }

    /** 校验 token；返回 {u,a,e} 或 null。 */
    public static JSONObject verify(String token) {
        if (token == null || token.isEmpty()) return null;
        try {
            int i = token.indexOf('.');
            if (i <= 0) return null;
            String body = token.substring(0, i);
            String sig = token.substring(i + 1);
            if (!constantEq(hex(hmac(body)), sig.toLowerCase(Locale.US))) return null;
            JSONObject p = new JSONObject(new String(b64d(body), StandardCharsets.UTF_8));
            long exp = p.optLong("e", 0);
            if (exp < System.currentTimeMillis()) return null;
            return p;
        } catch (Exception e) {
            return null;
        }
    }

    private static byte[] hmac(String body) throws Exception {
        Mac m = Mac.getInstance("HmacSHA256");
        m.init(new SecretKeySpec(secret(), "HmacSHA256"));
        return m.doFinal(body.getBytes(StandardCharsets.US_ASCII));
    }

    private static boolean constantEq(String a, String b) {
        if (a == null || b == null || a.length() != b.length()) return false;
        int d = 0;
        for (int i = 0; i < a.length(); i++) d |= a.charAt(i) ^ b.charAt(i);
        return d == 0;
    }

    private static String b64e(byte[] b) {
        return Base64.encodeToString(b, Base64.URL_SAFE | Base64.NO_PADDING | Base64.NO_WRAP);
    }

    private static byte[] b64d(String s) {
        return Base64.decode(s, Base64.URL_SAFE | Base64.NO_PADDING | Base64.NO_WRAP);
    }

    private static String hex(byte[] b) {
        StringBuilder sb = new StringBuilder(b.length * 2);
        for (byte x : b) sb.append(String.format("%02x", x & 0xff));
        return sb.toString();
    }

    private static byte[] unhex(String s) {
        int n = s.length() / 2;
        byte[] out = new byte[n];
        for (int i = 0; i < n; i++) {
            out[i] = (byte) Integer.parseInt(s.substring(i * 2, i * 2 + 2), 16);
        }
        return out;
    }
}
