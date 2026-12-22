package com.goneglobal.pocketsignalg

import org.json.JSONObject
import java.io.BufferedReader
import java.io.InputStreamReader
import java.net.HttpURLConnection
import java.net.URL

data class ApiResult(val ok: Boolean, val code: Int, val json: JSONObject, val error: String = "")

/**
 * Lightweight REST client connecting the Android APK to the PocketSignalG backend.
 * Zero broker credentials are ever stored or sent from the APK.
 */
object ApiClient {
    const val DEFAULT_BASE_URL = "http://10.0.2.2:8765"

    private fun cleanUrl(base: String, path: String): String {
        val b = base.trim().trimEnd('/')
        return if (path.startsWith("/")) "$b$path" else "$b/$path"
    }

    fun get(baseUrl: String, path: String, apiToken: String = ""): ApiResult {
        return request(baseUrl, "GET", path, null, apiToken)
    }

    fun post(baseUrl: String, path: String, body: JSONObject, apiToken: String = ""): ApiResult {
        return request(baseUrl, "POST", path, body.toString(), apiToken)
    }

    private fun request(baseUrl: String, method: String, path: String, body: String?, apiToken: String): ApiResult {
        var conn: HttpURLConnection? = null
        return try {
            val url = URL(cleanUrl(baseUrl, path))
            conn = (url.openConnection() as HttpURLConnection).apply {
                requestMethod = method
                connectTimeout = 5000
                readTimeout = 7000
                setRequestProperty("Accept", "application/json")
                setRequestProperty("Content-Type", "application/json")
                if (apiToken.isNotBlank()) {
                    setRequestProperty("Authorization", "Bearer ${apiToken.trim()}")
                }
                if (body != null) {
                    doOutput = true
                    outputStream.use { it.write(body.toByteArray(Charsets.UTF_8)) }
                }
            }
            val code = conn.responseCode
            val stream = if (code in 200..299) conn.inputStream else conn.errorStream
            val text = if (stream != null) {
                BufferedReader(InputStreamReader(stream, Charsets.UTF_8)).use { it.readText() }
            } else "{}"
            val parsed = try { JSONObject(text.ifBlank { "{}" }) } catch (_: Exception) { JSONObject() }
            if (code in 200..299) {
                ApiResult(true, code, parsed)
            } else {
                val msg = parsed.optString("error", parsed.optString("reason", "HTTP $code"))
                ApiResult(false, code, parsed, msg)
            }
        } catch (e: Exception) {
            ApiResult(false, 0, JSONObject(), e.message ?: "Connection failed")
        } finally {
            conn?.disconnect()
        }
    }
}
