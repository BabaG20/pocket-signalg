package com.goneglobal.pocketsignalg

import android.content.Context
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.DashPathEffect
import android.graphics.Paint
import android.graphics.Path
import android.util.AttributeSet
import android.view.View
import org.json.JSONArray
import org.json.JSONObject
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min

/**
 * Native institutional candlestick chart rendering verified OHLC candles,
 * EMA 9 (cyan), EMA 21 (amber), EMA 50 (purple), live price marker, and
 * RSI 14 sub-chart below. Never draws synthetic placeholder candles.
 */
class CandlestickChartView @JvmOverloads constructor(
    context: Context,
    attrs: AttributeSet? = null,
    defStyleAttr: Int = 0
) : View(context, attrs, defStyleAttr) {

    private var candles: JSONArray = JSONArray()
    private var ema9: JSONArray = JSONArray()
    private var ema21: JSONArray = JSONArray()
    private var ema50: JSONArray = JSONArray()
    private var rsi14: JSONArray = JSONArray()
    private var symbolLabel: String = "EURUSD"
    private var tfLabel: String = "M1"

    private val bgPaint = Paint().apply { color = Color.parseColor("#070B16") }
    private val gridPaint = Paint().apply { color = Color.parseColor("#162033"); strokeWidth = 1.5f }
    private val bullPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = Color.parseColor("#10B981"); strokeWidth = 2.5f }
    private val bearPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = Color.parseColor("#EF4444"); strokeWidth = 2.5f }
    private val ema9Paint = linePaint("#38BDF8", 2.8f)
    private val ema21Paint = linePaint("#F59E0B", 2.8f)
    private val ema50Paint = linePaint("#A855F7", 2.8f)
    private val rsiPaint = linePaint("#38BDF8", 2.6f)
    private val priceLinePaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.parseColor("#3B82F6")
        strokeWidth = 2f
        pathEffect = DashPathEffect(floatArrayOf(8f, 6f), 0f)
    }
    private val badgePaint = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = Color.parseColor("#3B82F6") }
    private val textPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.parseColor("#64748B")
        textSize = 24f
    }
    private val badgeTextPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.WHITE
        textSize = 23f
        isFakeBoldText = true
    }
    private val emptyPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.parseColor("#8B9BB4")
        textSize = 30f
        textAlign = Paint.Align.CENTER
    }
    private val subPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.parseColor("#475569")
        textSize = 24f
        textAlign = Paint.Align.CENTER
    }

    private fun linePaint(hex: String, width: Float) = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.parseColor(hex)
        strokeWidth = width
        style = Paint.Style.STROKE
        strokeCap = Paint.Cap.ROUND
        strokeJoin = Paint.Join.ROUND
    }

    fun updateData(chartJson: JSONObject?, symbol: String, tf: String) {
        symbolLabel = symbol
        tfLabel = tf
        candles = chartJson?.optJSONArray("items") ?: JSONArray()
        val ind = chartJson?.optJSONObject("indicators")
        ema9 = ind?.optJSONArray("ema9") ?: JSONArray()
        ema21 = ind?.optJSONArray("ema21") ?: JSONArray()
        ema50 = ind?.optJSONArray("ema50") ?: JSONArray()
        rsi14 = ind?.optJSONArray("rsi14") ?: JSONArray()
        invalidate()
    }

    private fun fmtPrice(v: Double): String {
        return when {
            v >= 100.0 -> String.format("%.2f", v)
            v >= 10.0 -> String.format("%.3f", v)
            else -> String.format("%.5f", v)
        }
    }

    override fun onDraw(canvas: Canvas) {
        super.onDraw(canvas)
        val w = width.toFloat()
        val h = height.toFloat()
        canvas.drawRect(0f, 0f, w, h, bgPaint)

        val total = candles.length()
        if (total < 2) {
            canvas.drawText("Waiting for verified candles", w / 2f, h / 2f - 10f, emptyPaint)
            canvas.drawText("$symbolLabel · $tfLabel · No synthetic data shown", w / 2f, h / 2f + 28f, subPaint)
            return
        }

        val count = min(total, 60)
        val startIdx = total - count
        val padL = 12f
        val padR = 120f
        val padT = 22f
        val mainBottom = h * 0.72f
        val rsiTop = h * 0.77f
        val rsiBottom = h - 14f
        val chartW = max(1f, w - padL - padR)
        val mainH = max(1f, mainBottom - padT)

        var hi = Double.NEGATIVE_INFINITY
        var lo = Double.POSITIVE_INFINITY
        for (i in startIdx until total) {
            val c = candles.optJSONObject(i) ?: continue
            hi = max(hi, c.optDouble("high", hi))
            lo = min(lo, c.optDouble("low", lo))
            listOf(ema9, ema21, ema50).forEach { arr ->
                if (!arr.isNull(i)) {
                    val v = arr.optDouble(i, Double.NaN)
                    if (!v.isNaN()) {
                        hi = max(hi, v)
                        lo = min(lo, v)
                    }
                }
            }
        }
        if (!hi.isFinite() || !lo.isFinite()) return
        val range = if (hi - lo > 1e-9) hi - lo else 1e-6
        fun yPrice(v: Double): Float = padT + (((hi - v) / range) * mainH).toFloat()

        // Grid + price axis
        for (g in 0..4) {
            val yy = padT + (g * mainH / 4f)
            canvas.drawLine(padL, yy, w - padR, yy, gridPaint)
            val p = hi - (g * range / 4.0)
            canvas.drawText(fmtPrice(p), w - padR + 10f, yy + 8f, textPaint)
        }

        val step = chartW / count
        val bodyW = max(4f, min(14f, step * 0.62f))

        // Candlesticks
        for (k in 0 until count) {
            val i = startIdx + k
            val c = candles.optJSONObject(i) ?: continue
            val o = c.optDouble("open")
            val cl = c.optDouble("close")
            val hVal = c.optDouble("high")
            val lVal = c.optDouble("low")
            val cx = padL + k * step + step / 2f
            val p = if (cl >= o) bullPaint else bearPaint
            canvas.drawLine(cx, yPrice(hVal), cx, yPrice(lVal), p)
            val yo = yPrice(o)
            val yc = yPrice(cl)
            val top = min(yo, yc)
            val bot = max(top + 2.5f, max(yo, yc))
            canvas.drawRect(cx - bodyW / 2f, top, cx + bodyW / 2f, bot, p)
        }

        // EMA Lines
        fun drawOverlay(arr: JSONArray, paint: Paint) {
            val path = Path()
            var started = false
            for (k in 0 until count) {
                val i = startIdx + k
                if (i >= arr.length() || arr.isNull(i)) continue
                val v = arr.optDouble(i, Double.NaN)
                if (v.isNaN()) continue
                val cx = padL + k * step + step / 2f
                val cy = yPrice(v)
                if (!started) { path.moveTo(cx, cy); started = true } else path.lineTo(cx, cy)
            }
            if (started) canvas.drawPath(path, paint)
        }
        drawOverlay(ema50, ema50Paint)
        drawOverlay(ema21, ema21Paint)
        drawOverlay(ema9, ema9Paint)

        // Last price dashed line + badge
        val lastClose = candles.optJSONObject(total - 1)?.optDouble("close") ?: return
        val ly = yPrice(lastClose)
        canvas.drawLine(padL, ly, w - padR, ly, priceLinePaint)
        canvas.drawRoundRect(w - padR + 4f, ly - 15f, w - 4f, ly + 15f, 6f, 6f, badgePaint)
        canvas.drawText(fmtPrice(lastClose), w - padR + 10f, ly + 8f, badgeTextPaint)

        // Divider + RSI 14 Sub-Chart
        canvas.drawLine(padL, rsiTop - 8f, w - padR, rsiTop - 8f, gridPaint)
        val rsiH = max(1f, rsiBottom - rsiTop)
        fun yRsi(v: Double): Float = rsiTop + (((100.0 - v.coerceIn(0.0, 100.0)) / 100.0) * rsiH).toFloat()
        listOf(30.0, 50.0, 70.0).forEach { lvl ->
            val ry = yRsi(lvl)
            canvas.drawLine(padL, ry, w - padR, ry, gridPaint)
            canvas.drawText(lvl.toInt().toString(), w - padR + 10f, ry + 7f, textPaint)
        }
        canvas.drawText("RSI 14", padL + 6f, rsiTop + 18f, textPaint)
        val rsiPath = Path()
        var rStarted = false
        for (k in 0 until count) {
            val i = startIdx + k
            if (i >= rsi14.length() || rsi14.isNull(i)) continue
            val rv = rsi14.optDouble(i, Double.NaN)
            if (rv.isNaN()) continue
            val cx = padL + k * step + step / 2f
            val cy = yRsi(rv)
            if (!rStarted) { rsiPath.moveTo(cx, cy); rStarted = true } else rsiPath.lineTo(cx, cy)
        }
        if (rStarted) canvas.drawPath(rsiPath, rsiPaint)
    }
}
