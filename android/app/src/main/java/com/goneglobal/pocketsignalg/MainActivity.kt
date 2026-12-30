package com.goneglobal.pocketsignalg

import android.app.AlertDialog
import android.content.Context
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.text.InputType
import android.view.Gravity
import android.view.View
import android.widget.AdapterView
import android.widget.ArrayAdapter
import android.widget.Button
import android.widget.CheckBox
import android.widget.EditText
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ProgressBar
import android.widget.ScrollView
import android.widget.Spinner
import android.widget.Switch
import android.widget.TextView
import android.widget.Toast
import androidx.appcompat.app.AppCompatActivity
import org.json.JSONArray
import org.json.JSONObject
import java.util.Locale
import java.util.concurrent.Executors

/**
 * PocketSignalG Native Android Trading Terminal.
 *
 * Launches directly to the main institutional dashboard — NO login, NO registration,
 * NO password onboarding, and NO broker credentials stored inside the APK.
 */
class MainActivity : AppCompatActivity() {

    private val bgColor = Color.parseColor("#060913")
    private val elevColor = Color.parseColor("#0B101D")
    private val cardColor = Color.parseColor("#0F1626")
    private val lineColor = Color.parseColor("#1E293B")
    private val textColor = Color.parseColor("#E8EEF7")
    private val mutedColor = Color.parseColor("#8B9BB4")
    private val greenColor = Color.parseColor("#10B981")
    private val redColor = Color.parseColor("#EF4444")
    private val blueColor = Color.parseColor("#3B82F6")
    private val cyanColor = Color.parseColor("#38BDF8")
    private val amberColor = Color.parseColor("#F59E0B")

    private val io = Executors.newSingleThreadExecutor()
    private val main = Handler(Looper.getMainLooper())
    private val prefs by lazy { getSharedPreferences("pocketsignalg_cfg", Context.MODE_PRIVATE) }

    private var baseUrl: String
        get() = prefs.getString("backend_url", ApiClient.DEFAULT_BASE_URL) ?: ApiClient.DEFAULT_BASE_URL
        set(v) = prefs.edit().putString("backend_url", v.trim().trimEnd('/')).apply()

    private var apiToken: String
        get() = prefs.getString("api_token", "") ?: ""
        set(v) = prefs.edit().putString("api_token", v.trim()).apply()

    private var selectedSymbol = "EURUSD"
    private var selectedTimeframe = "M1"
    private var currentTab = "dashboard"
    private var autoTradingOn = false
    private var emergencyStopped = false
    private var isLiveMode = false
    private val symbolsList = mutableListOf("EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "EURUSD_otc", "GBPUSD_otc", "USDJPY_otc", "AUDUSD_otc")
    private var spinnerUpdating = false

    // Header & Banner
    private lateinit var connDot: View
    private lateinit var connText: TextView
    private lateinit var signalBars: List<View>
    private lateinit var haltBanner: LinearLayout
    private lateinit var haltText: TextView

    // Dynamic Content Body & Nav
    private lateinit var contentScroll: ScrollView
    private lateinit var contentContainer: LinearLayout
    private val navButtons = mutableMapOf<String, TextView>()

    // Dashboard widgets
    private lateinit var statBalance: TextView
    private lateinit var statTodayProfit: TextView
    private lateinit var statWinRate: TextView
    private lateinit var statTotalTrades: TextView
    private lateinit var statDailyHint: TextView
    private lateinit var statWLHint: TextView
    private lateinit var statFeedHint: TextView
    private lateinit var pairSpinner: Spinner
    private lateinit var marketBadge: TextView
    private lateinit var livePriceTv: TextView
    private lateinit var chartView: CandlestickChartView
    private lateinit var legendTv: TextView
    private val tfButtons = mutableMapOf<String, TextView>()

    private lateinit var aiRecBadge: TextView
    private lateinit var aiRegimeTv: TextView
    private lateinit var aiConfVal: TextView
    private lateinit var aiConfBar: ProgressBar
    private lateinit var aiTrendTv: TextView
    private lateinit var aiMomTv: TextView
    private lateinit var aiRsiTv: TextView
    private lateinit var aiMacdTv: TextView
    private lateinit var aiVolTv: TextView
    private lateinit var aiVotesTv: TextView
    private lateinit var aiExplainTv: TextView

    private lateinit var demoModeBtn: TextView
    private lateinit var liveModeBtn: TextView
    private lateinit var autoSwitch: Switch
    private lateinit var amountEt: EditText
    private lateinit var expirySpinner: Spinner
    private lateinit var stopBtn: Button
    private lateinit var feedbackTv: TextView

    private lateinit var perfProfitTv: TextView
    private lateinit var perfLossTv: TextView
    private lateinit var perfDdTv: TextView
    private lateinit var perfNetTv: TextView

    private var lastDashboard: JSONObject? = null
    private val refreshRunnable = object : Runnable {
        override fun run() {
            fetchDashboard()
            main.postDelayed(this, 5000L)
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(buildRootLayout())
        loadInstruments()
        showTab("dashboard")
        main.post(refreshRunnable)
    }

    override fun onDestroy() {
        main.removeCallbacks(refreshRunnable)
        io.shutdownNow()
        super.onDestroy()
    }

    private fun dp(v: Int): Int = (v * resources.displayMetrics.density).toInt()

    private fun roundedBg(fill: Int, radiusDp: Int = 10, strokeColor: Int = Color.TRANSPARENT, strokeDp: Int = 0): GradientDrawable {
        return GradientDrawable().apply {
            setColor(fill)
            cornerRadius = dp(radiusDp).toFloat()
            if (strokeDp > 0) setStroke(dp(strokeDp), strokeColor)
        }
    }

    private fun txt(text: String, sizeSp: Float = 13f, color: Int = textColor, bold: Boolean = false): TextView {
        return TextView(this).apply {
            this.text = text
            textSize = sizeSp
            setTextColor(color)
            if (bold) setTypeface(null, Typeface.BOLD)
        }
    }

    private fun card(): LinearLayout = LinearLayout(this).apply {
        orientation = LinearLayout.VERTICAL
        background = roundedBg(cardColor, 12, lineColor, 1)
        setPadding(dp(12), dp(12), dp(12), dp(12))
        layoutParams = LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT,
            LinearLayout.LayoutParams.WRAP_CONTENT
        ).apply { bottomMargin = dp(10) }
    }

    private fun buildRootLayout(): View {
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(bgColor)
        }

        // A. Header
        val header = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setBackgroundColor(elevColor)
            setPadding(dp(12), dp(10), dp(12), dp(10))
        }
        val logo = ImageView(this).apply {
            setImageResource(R.drawable.ic_pocketsignalg)
            layoutParams = LinearLayout.LayoutParams(dp(30), dp(30)).apply { rightMargin = dp(8) }
        }
        val brandCol = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
            addView(txt("PocketSignalG", 16f, textColor, true))
            addView(txt("AI AUTONOMOUS TRADER", 9f, cyanColor, true))
        }
        val connPill = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            background = roundedBg(bgColor, 16, lineColor, 1)
            setPadding(dp(8), dp(4), dp(8), dp(4))
        }
        connDot = View(this).apply {
            background = roundedBg(redColor, 8)
            layoutParams = LinearLayout.LayoutParams(dp(8), dp(8)).apply { rightMargin = dp(5) }
        }
        connText = txt("OFFLINE", 9.5f, textColor, true)
        connPill.addView(connDot)
        connPill.addView(connText)

        // Signal strength 4-bars
        val barsRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.BOTTOM
            layoutParams = LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, dp(16)).apply {
                leftMargin = dp(8); rightMargin = dp(8)
            }
        }
        val barList = mutableListOf<View>()
        listOf(5, 8, 12, 16).forEach { h ->
            val b = View(this).apply {
                setBackgroundColor(Color.parseColor("#263246"))
                layoutParams = LinearLayout.LayoutParams(dp(3), dp(h)).apply { leftMargin = dp(2) }
            }
            barList.add(b)
            barsRow.addView(b)
        }
        signalBars = barList

        val settingsBtn = txt("⚙", 18f, textColor, true).apply {
            gravity = Gravity.CENTER
            background = roundedBg(cardColor, 8, lineColor, 1)
            layoutParams = LinearLayout.LayoutParams(dp(34), dp(34))
            setOnClickListener { showSettingsDialog() }
        }

        header.addView(logo)
        header.addView(brandCol)
        header.addView(connPill)
        header.addView(barsRow)
        header.addView(settingsBtn)
        root.addView(header)

        // Emergency/Halt Banner
        haltBanner = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            background = roundedBg(Color.parseColor("#3B1219"), 8, redColor, 1)
            setPadding(dp(10), dp(8), dp(10), dp(8))
            visibility = View.GONE
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { setMargins(dp(10), dp(6), dp(10), 0) }
        }
        haltText = txt("Emergency Stop Active", 11f, Color.parseColor("#FECACA"), true).apply {
            layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
        }
        val resetBannerBtn = txt("RESET", 10f, textColor, true).apply {
            background = roundedBg(amberColor, 6)
            setTextColor(Color.parseColor("#111827"))
            setPadding(dp(10), dp(5), dp(10), dp(5))
            setOnClickListener { resetEmergencyStop() }
        }
        haltBanner.addView(haltText)
        haltBanner.addView(resetBannerBtn)
        root.addView(haltBanner)

        // Main scrollable content
        contentScroll = ScrollView(this).apply {
            layoutParams = LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, 0, 1f)
        }
        contentContainer = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(10), dp(10), dp(10), dp(12))
        }
        contentScroll.addView(contentContainer)
        root.addView(contentScroll)

        // H. Bottom Navigation (6 tabs)
        val bottomNav = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            setBackgroundColor(elevColor)
            setPadding(dp(2), dp(8), dp(2), dp(10))
        }
        val tabs = listOf(
            "dashboard" to "Dashboard",
            "signals" to "Signals",
            "history" to "History",
            "analytics" to "Analytics",
            "risk" to "Risk",
            "more" to "More"
        )
        tabs.forEach { (key, label) ->
            val btn = txt(label, 10.5f, mutedColor, true).apply {
                gravity = Gravity.CENTER
                setPadding(dp(2), dp(6), dp(2), dp(6))
                layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
                setOnClickListener { showTab(key) }
            }
            navButtons[key] = btn
            bottomNav.addView(btn)
        }
        root.addView(bottomNav)
        return root
    }

    private fun showTab(tab: String) {
        currentTab = tab
        navButtons.forEach { (k, tv) ->
            tv.setTextColor(if (k == tab) cyanColor else mutedColor)
            tv.background = if (k == tab) roundedBg(Color.parseColor("#11213D"), 8) else null
        }
        contentContainer.removeAllViews()
        when (tab) {
            "dashboard" -> {
                buildDashboardView()
                lastDashboard?.let { applyDashboardJson(it) }
            }
            "signals" -> buildSignalsAndScannerView()
            "history" -> buildHistoryView()
            "analytics" -> buildAnalyticsView()
            "risk" -> buildRiskView()
            "more" -> buildMoreView()
        }
    }

    private fun buildDashboardView() {
        // B. Account Statistics (2x2 on phone)
        val kpiRow1 = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        val kpiRow2 = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { bottomMargin = dp(10) }
        }
        statBalance = txt("—", 18f, textColor, true)
        statTodayProfit = txt("$0.00", 18f, textColor, true)
        statWinRate = txt("—", 18f, textColor, true)
        statTotalTrades = txt("0", 18f, textColor, true)
        statDailyHint = txt("0 trades today", 10f, cyanColor)
        statWLHint = txt("0W · 0L", 10f, cyanColor)
        statFeedHint = txt("Awaiting feed", 10f, cyanColor)

        fun kpiBox(label: String, valueTv: TextView, hintTv: TextView, rightMarginDp: Int): LinearLayout =
            LinearLayout(this).apply {
                orientation = LinearLayout.VERTICAL
                background = roundedBg(cardColor, 10, lineColor, 1)
                setPadding(dp(11), dp(9), dp(11), dp(9))
                layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f).apply {
                    rightMargin = dp(rightMarginDp)
                    bottomMargin = dp(8)
                }
                addView(txt(label, 9f, mutedColor, true))
                addView(valueTv)
                addView(hintTv)
            }

        kpiRow1.addView(kpiBox("DEMO BALANCE", statBalance, txt("DEMO LEDGER", 10f, cyanColor), 8))
        kpiRow1.addView(kpiBox("TODAY'S PROFIT", statTodayProfit, statDailyHint, 0))
        kpiRow2.addView(kpiBox("WIN RATE", statWinRate, statWLHint, 8))
        kpiRow2.addView(kpiBox("TOTAL TRADES", statTotalTrades, statFeedHint, 0))
        contentContainer.addView(kpiRow1)
        contentContainer.addView(kpiRow2)

        // C. Live Trading Chart Card
        val chartCard = card()
        val chartTop = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        pairSpinner = Spinner(this).apply {
            layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
            adapter = ArrayAdapter(this@MainActivity, android.R.layout.simple_spinner_dropdown_item, symbolsList)
            onItemSelectedListener = object : AdapterView.OnItemSelectedListener {
                override fun onItemSelected(p: AdapterView<*>?, v: View?, pos: Int, id: Long) {
                    if (spinnerUpdating) return
                    val chosen = symbolsList[pos]
                    if (chosen != selectedSymbol) {
                        selectedSymbol = chosen
                        marketBadge.text = if (chosen.lowercase().contains("otc")) "OTC" else "REAL"
                        selectInstrumentRemote(chosen)
                    }
                }
                override fun onNothingSelected(p: AdapterView<*>?) {}
            }
        }
        marketBadge = txt("REAL", 9.5f, cyanColor, true).apply {
            background = roundedBg(Color.parseColor("#0F2444"), 5, cyanColor, 1)
            setPadding(dp(6), dp(3), dp(6), dp(3))
            layoutParams = LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT).apply {
                leftMargin = dp(6); rightMargin = dp(8)
            }
        }
        livePriceTv = txt("—", 14f, textColor, true)
        chartTop.addView(pairSpinner)
        chartTop.addView(marketBadge)
        chartTop.addView(livePriceTv)
        chartCard.addView(chartTop)

        // Timeframes M1, M5, M15, M30, H1
        val tfRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { topMargin = dp(8); bottomMargin = dp(6) }
        }
        listOf("M1", "M5", "M15", "M30", "H1").forEach { tf ->
            val b = txt(tf, 11f, if (tf == selectedTimeframe) Color.WHITE else mutedColor, true).apply {
                gravity = Gravity.CENTER
                background = roundedBg(if (tf == selectedTimeframe) blueColor else elevColor, 6, lineColor, 1)
                setPadding(dp(8), dp(5), dp(8), dp(5))
                layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f).apply {
                    rightMargin = dp(4)
                }
                setOnClickListener {
                    selectedTimeframe = tf
                    updateTfHighlight()
                    postControls(JSONObject().put("selected_timeframe", tf))
                }
            }
            tfButtons[tf] = b
            tfRow.addView(b)
        }
        chartCard.addView(tfRow)

        legendTv = txt("EMA9 —  ·  EMA21 —  ·  EMA50 —  ·  RSI —", 10f, mutedColor)
        chartCard.addView(legendTv)

        chartView = CandlestickChartView(this).apply {
            layoutParams = LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, dp(235)).apply {
                topMargin = dp(6)
            }
        }
        chartCard.addView(chartView)
        contentContainer.addView(chartCard)

        // D. AI Analysis Panel
        val aiCard = card().apply {
            background = roundedBg(Color.parseColor("#0D1629"), 12, blueColor, 1)
        }
        val aiHead = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER_VERTICAL }
        aiHead.addView(txt("AI Analysis", 15f, cyanColor, true).apply {
            layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
        })
        aiRegimeTv = txt("WAITING", 9.5f, cyanColor, true).apply {
            background = roundedBg(Color.parseColor("#11284C"), 10, cyanColor, 1)
            setPadding(dp(8), dp(3), dp(8), dp(3))
        }
        aiHead.addView(aiRegimeTv)
        aiCard.addView(aiHead)

        val aiRecRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            layoutParams = LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT).apply {
                topMargin = dp(8); bottomMargin = dp(8)
            }
        }
        aiRecBadge = txt("WAIT", 18f, Color.parseColor("#CBD5E1"), true).apply {
            gravity = Gravity.CENTER
            background = roundedBg(Color.parseColor("#1E293B"), 10, Color.parseColor("#475569"), 1)
            setPadding(dp(16), dp(10), dp(16), dp(10))
            layoutParams = LinearLayout.LayoutParams(dp(96), LinearLayout.LayoutParams.WRAP_CONTENT).apply { rightMargin = dp(10) }
        }
        val confCol = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
        }
        val confTop = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        confTop.addView(txt("AI Confidence", 11f, mutedColor).apply {
            layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
        })
        aiConfVal = txt("0.0%", 12f, textColor, true)
        confTop.addView(aiConfVal)
        aiConfBar = ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal).apply {
            max = 100
            progress = 0
            layoutParams = LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, dp(8)).apply { topMargin = dp(4) }
        }
        confCol.addView(confTop)
        confCol.addView(aiConfBar)
        aiRecRow.addView(aiRecBadge)
        aiRecRow.addView(confCol)
        aiCard.addView(aiRecRow)

        aiTrendTv = txt("Unavailable", 11.5f, textColor, true)
        aiMomTv = txt("Unavailable", 11.5f, textColor, true)
        aiRsiTv = txt("—", 11.5f, textColor, true)
        aiMacdTv = txt("—", 11.5f, textColor, true)
        aiVolTv = txt("Unavailable", 11.5f, textColor, true)
        aiVotesTv = txt("—", 11.5f, textColor, true)

        fun metricPair(k1: String, v1: TextView, k2: String, v2: TextView): LinearLayout {
            return LinearLayout(this).apply {
                orientation = LinearLayout.HORIZONTAL
                layoutParams = LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT).apply { bottomMargin = dp(6) }
                listOf(k1 to v1, k2 to v2).forEachIndexed { idx, (k, v) ->
                    val cell = LinearLayout(this@MainActivity).apply {
                        orientation = LinearLayout.VERTICAL
                        background = roundedBg(elevColor, 7, lineColor, 1)
                        setPadding(dp(8), dp(6), dp(8), dp(6))
                        layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f).apply {
                            if (idx == 0) rightMargin = dp(6)
                        }
                        addView(txt(k, 9f, mutedColor, true))
                        addView(v)
                    }
                    addView(cell)
                }
            }
        }
        aiCard.addView(metricPair("TREND", aiTrendTv, "MOMENTUM", aiMomTv))
        aiCard.addView(metricPair("RSI 14", aiRsiTv, "MACD", aiMacdTv))
        aiCard.addView(metricPair("VOLATILITY", aiVolTv, "CONFIRMATIONS", aiVotesTv))

        aiExplainTv = txt("Waiting for validated candles before generating trading recommendations.", 11.5f, Color.parseColor("#DBEAFE")).apply {
            background = roundedBg(Color.parseColor("#0D2140"), 8, blueColor, 1)
            setPadding(dp(9), dp(8), dp(9), dp(8))
        }
        aiCard.addView(aiExplainTv)
        contentContainer.addView(aiCard)

        // E. Trading Controls + F. Main Trading Buttons
        val ctrlCard = card()
        val ctrlRow1 = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            layoutParams = LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT).apply { bottomMargin = dp(8) }
        }
        demoModeBtn = txt("DEMO", 11f, Color.WHITE, true).apply {
            gravity = Gravity.CENTER
            background = roundedBg(blueColor, 6)
            setPadding(dp(12), dp(8), dp(12), dp(8))
            layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f).apply { rightMargin = dp(4) }
            setOnClickListener { postControls(JSONObject().put("mode", "DEMO")) }
        }
        liveModeBtn = txt("LIVE", 11f, mutedColor, true).apply {
            gravity = Gravity.CENTER
            background = roundedBg(elevColor, 6, lineColor, 1)
            setPadding(dp(12), dp(8), dp(12), dp(8))
            layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f).apply { rightMargin = dp(8) }
            setOnClickListener {
                postControls(JSONObject().put("mode", "LIVE").put("live_confirm", false))
            }
        }
        autoSwitch = Switch(this).apply {
            text = "AUTO "
            setTextColor(textColor)
            textSize = 11f
            setOnCheckedChangeListener { _, checked ->
                if (checked != autoTradingOn) {
                    postControls(JSONObject().put("auto_trading", checked))
                }
            }
        }
        ctrlRow1.addView(demoModeBtn)
        ctrlRow1.addView(liveModeBtn)
        ctrlRow1.addView(autoSwitch)
        ctrlCard.addView(ctrlRow1)

        val ctrlRow2 = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            layoutParams = LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT).apply { bottomMargin = dp(10) }
        }
        amountEt = EditText(this).apply {
            setText("10")
            hint = "Amount ($)"
            inputType = InputType.TYPE_CLASS_NUMBER or InputType.TYPE_NUMBER_FLAG_DECIMAL
            setTextColor(textColor)
            setHintTextColor(mutedColor)
            background = roundedBg(elevColor, 7, lineColor, 1)
            setPadding(dp(10), dp(8), dp(10), dp(8))
            layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f).apply { rightMargin = dp(8) }
        }
        val expiries = listOf("60 sec", "120 sec", "180 sec", "300 sec", "900 sec")
        expirySpinner = Spinner(this).apply {
            adapter = ArrayAdapter(this@MainActivity, android.R.layout.simple_spinner_dropdown_item, expiries)
            layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
        }
        ctrlRow2.addView(amountEt)
        ctrlRow2.addView(expirySpinner)
        ctrlCard.addView(ctrlRow2)

        val btnRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            layoutParams = LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT).apply { bottomMargin = dp(8) }
        }
        val callBtn = Button(this).apply {
            text = "▲ CALL / HIGHER"
            setTextColor(Color.WHITE)
            isAllCaps = false
            setTypeface(null, Typeface.BOLD)
            background = roundedBg(greenColor, 10)
            layoutParams = LinearLayout.LayoutParams(0, dp(50), 1f).apply { rightMargin = dp(6) }
            setOnClickListener { placeOrder("CALL") }
        }
        val putBtn = Button(this).apply {
            text = "▼ PUT / LOWER"
            setTextColor(Color.WHITE)
            isAllCaps = false
            setTypeface(null, Typeface.BOLD)
            background = roundedBg(redColor, 10)
            layoutParams = LinearLayout.LayoutParams(0, dp(50), 1f)
            setOnClickListener { placeOrder("PUT") }
        }
        btnRow.addView(callBtn)
        btnRow.addView(putBtn)
        ctrlCard.addView(btnRow)

        stopBtn = Button(this).apply {
            text = "■ EMERGENCY STOP"
            setTextColor(Color.parseColor("#FCA5A5"))
            isAllCaps = false
            setTypeface(null, Typeface.BOLD)
            background = roundedBg(Color.parseColor("#1E293B"), 10, redColor, 1)
            layoutParams = LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, dp(46))
            setOnClickListener {
                if (emergencyStopped) resetEmergencyStop() else triggerEmergencyStop()
            }
        }
        ctrlCard.addView(stopBtn)
        feedbackTv = txt("", 11f, cyanColor).apply {
            setPadding(dp(2), dp(6), dp(2), 0)
        }
        ctrlCard.addView(feedbackTv)
        contentContainer.addView(ctrlCard)

        // G. Performance Overview
        val perfCard = card()
        perfCard.addView(txt("Performance Overview", 14f, textColor, true).apply {
            layoutParams = LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT).apply { bottomMargin = dp(8) }
        })
        perfProfitTv = txt("$0.00", 15f, greenColor, true)
        perfLossTv = txt("$0.00", 15f, redColor, true)
        perfDdTv = txt("0.00%", 15f, amberColor, true)
        perfNetTv = txt("$0.00", 15f, textColor, true)

        val pRow1 = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        val pRow2 = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        fun pBox(lbl: String, v: TextView, mr: Int): LinearLayout = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            background = roundedBg(elevColor, 8, lineColor, 1)
            setPadding(dp(10), dp(8), dp(10), dp(8))
            layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f).apply {
                rightMargin = dp(mr); bottomMargin = dp(6)
            }
            addView(txt(lbl, 10f, mutedColor))
            addView(v)
        }
        pRow1.addView(pBox("Total Profit", perfProfitTv, 6))
        pRow1.addView(pBox("Total Loss", perfLossTv, 0))
        pRow2.addView(pBox("Drawdown", perfDdTv, 6))
        pRow2.addView(pBox("Net Result", perfNetTv, 0))
        perfCard.addView(pRow1)
        perfCard.addView(pRow2)
        contentContainer.addView(perfCard)
    }

    private fun updateTfHighlight() {
        tfButtons.forEach { (tf, tv) ->
            val active = tf == selectedTimeframe
            tv.setTextColor(if (active) Color.WHITE else mutedColor)
            tv.background = roundedBg(if (active) blueColor else elevColor, 6, lineColor, 1)
        }
    }

    private fun fmtUsd(v: Double): String {
        val sign = if (v < 0) "-" else ""
        return sign + "$" + String.format(Locale.US, "%,.2f", kotlin.math.abs(v))
    }

    private fun applyDashboardJson(json: JSONObject) {
        val s = json.optJSONObject("summary") ?: return
        val m = s.optJSONObject("metrics") ?: JSONObject()
        val ws = json.optJSONObject("ws") ?: JSONObject()
        val bridge = json.optJSONObject("bridge") ?: JSONObject()
        val analysis = json.optJSONObject("analysis") ?: JSONObject()
        val ai = analysis.optJSONObject("ai") ?: JSONObject()

        val feedLive = s.optBoolean("feed_live", false)
        val wsState = ws.optString("state", "SSID_NOT_CONFIGURED")
        val authExpired = ws.optBoolean("auth_expired", false)
        val verified = ws.optBoolean("verified_against_chart", false)
        val freshness = ws.optString("data_freshness", s.optString("data_freshness", "NO_DATA"))
        val bState = bridge.optString("state", "NOT_STARTED")

        connDot.background = roundedBg(if (authExpired) redColor else if (feedLive) greenColor else amberColor, 8)
        connText.text = when {
            authExpired -> "AUTH EXPIRED"
            feedLive && verified -> "VERIFIED LIVE"
            feedLive -> "LIVE FEED"
            wsState == "AUTHENTICATED" -> "WS AUTH OK"
            wsState == "CONNECTING" || wsState == "RECONNECTING" -> wsState
            else -> "API ONLINE"
        }
        val level = when {
            authExpired -> 0
            feedLive && verified -> 4
            feedLive -> 3
            wsState == "AUTHENTICATED" || bState == "CONNECTED" -> 2
            else -> 1
        }
        signalBars.forEachIndexed { idx, v ->
            v.setBackgroundColor(
                when {
                    idx < level && feedLive -> greenColor
                    idx < level -> amberColor
                    else -> Color.parseColor("#263246")
                }
            )
        }

        emergencyStopped = s.optBoolean("emergency_stopped", false)
        autoTradingOn = s.optBoolean("auto_trading", false)
        isLiveMode = s.optString("mode", "DEMO") == "LIVE"
        val haltReason = s.optString("halt_reason", "")
        if (authExpired || emergencyStopped || (haltReason.isNotBlank() && haltReason != "null")) {
            haltBanner.visibility = View.VISIBLE
            haltText.text = when {
                authExpired -> "Pocket Option SSID expired — trading stopped. Update session on server."
                haltReason.isNotBlank() && haltReason != "null" -> haltReason
                else -> "Emergency Stop Active"
            }
        } else {
            haltBanner.visibility = View.GONE
        }

        if (currentTab != "dashboard") return

        statBalance.text = fmtUsd(s.optDouble("demo_balance", 0.0))
        val dpVal = m.optDouble("daily_pnl", 0.0)
        statTodayProfit.text = (if (dpVal >= 0) "+" else "") + fmtUsd(dpVal)
        statTodayProfit.setTextColor(if (dpVal > 0) greenColor else if (dpVal < 0) redColor else textColor)
        statDailyHint.text = "${m.optInt("daily_trades", 0)} trades today"
        statWinRate.text = if (m.isNull("win_rate")) "—" else String.format(Locale.US, "%.1f%%", m.optDouble("win_rate"))
        statWLHint.text = "${m.optInt("wins", 0)}W · ${m.optInt("losses", 0)}L"
        statTotalTrades.text = m.optInt("total_trades", 0).toString()
        statFeedHint.text = if (feedLive) "$freshness · ${if (verified) "Verified" else "Unverified"}" else "WS: ${wsState.replace("_", " ")}"

        val chart = json.optJSONObject("chart")
        chartView.updateData(chart, selectedSymbol, selectedTimeframe)
        val items = chart?.optJSONArray("items")
        if (items != null && items.length() > 0) {
            val lastClose = items.optJSONObject(items.length() - 1)?.optDouble("close") ?: 0.0
            livePriceTv.text = if (lastClose >= 100) String.format(Locale.US, "%.2f", lastClose) else String.format(Locale.US, "%.5f", lastClose)
        } else {
            livePriceTv.text = "—"
        }
        val ind = analysis.optJSONObject("indicators") ?: JSONObject()
        legendTv.text = "EMA9 ${optFmt(ind, "ema9")} · EMA21 ${optFmt(ind, "ema21")} · EMA50 ${optFmt(ind, "ema50")} · RSI ${optFmt(ind, "rsi14", 1)}"

        val rec = ai.optString("recommendation", "WAIT")
        aiRecBadge.text = rec
        val recBg = when (rec) {
            "CALL" -> greenColor
            "PUT" -> redColor
            else -> Color.parseColor("#1E293B")
        }
        aiRecBadge.background = roundedBg(recBg, 10)
        aiRecBadge.setTextColor(Color.WHITE)
        val conf = ai.optDouble("ai_confidence", 0.0)
        aiConfVal.text = String.format(Locale.US, "%.1f%%", conf)
        aiConfBar.progress = conf.toInt().coerceIn(0, 100)
        aiRegimeTv.text = ai.optString("regime", "WAITING").replace("_", " ")
        aiTrendTv.text = ai.optString("trend", "Unavailable")
        aiMomTv.text = ai.optString("momentum", "Unavailable")
        aiRsiTv.text = if (ai.isNull("rsi")) "—" else String.format(Locale.US, "%.2f", ai.optDouble("rsi"))
        aiMacdTv.text = ai.optString("macd_label", "—")
        aiVolTv.text = ai.optString("volatility", "Unavailable")
        aiVotesTv.text = if (analysis.optString("data_status") == "VALIDATED") "${ai.optInt("call_votes", 0)}C / ${ai.optInt("put_votes", 0)}P" else "—"
        aiExplainTv.text = ai.optString("explanation", analysis.optString("reason", "Waiting for verified data."))

        demoModeBtn.background = roundedBg(if (!isLiveMode) blueColor else elevColor, 6, lineColor, 1)
        demoModeBtn.setTextColor(if (!isLiveMode) Color.WHITE else mutedColor)
        liveModeBtn.background = roundedBg(if (isLiveMode) redColor else elevColor, 6, lineColor, 1)
        liveModeBtn.setTextColor(if (isLiveMode) Color.WHITE else mutedColor)
        if (autoSwitch.isChecked != autoTradingOn) autoSwitch.isChecked = autoTradingOn
        stopBtn.text = if (emergencyStopped) "RESET EMERGENCY STOP" else "■ EMERGENCY STOP"
        stopBtn.background = roundedBg(if (emergencyStopped) amberColor else Color.parseColor("#1E293B"), 10, if (emergencyStopped) amberColor else redColor, 1)
        stopBtn.setTextColor(if (emergencyStopped) Color.parseColor("#111827") else Color.parseColor("#FCA5A5"))

        perfProfitTv.text = fmtUsd(m.optDouble("total_profit", 0.0))
        perfLossTv.text = fmtUsd(m.optDouble("total_loss", 0.0))
        perfDdTv.text = String.format(Locale.US, "%.2f%%", m.optDouble("drawdown_pct", 0.0))
        val net = m.optDouble("net_result", 0.0)
        perfNetTv.text = (if (net >= 0) "+" else "") + fmtUsd(net)
        perfNetTv.setTextColor(if (net > 0) greenColor else if (net < 0) redColor else textColor)
    }

    private fun optFmt(obj: JSONObject, key: String, dec: Int = 5): String {
        if (!obj.has(key) || obj.isNull(key)) return "—"
        val v = obj.optDouble(key, Double.NaN)
        return if (v.isNaN()) "—" else String.format(Locale.US, "%.${dec}f", v)
    }

    private fun loadInstruments() {
        io.execute {
            val res = ApiClient.get(baseUrl, "/api/instruments", apiToken)
            if (res.ok) {
                val arr = res.json.optJSONArray("items") ?: JSONArray()
                val loaded = mutableListOf<String>()
                for (i in 0 until arr.length()) {
                    arr.optJSONObject(i)?.optString("symbol")?.takeIf { it.isNotBlank() }?.let { loaded.add(it) }
                }
                if (loaded.isNotEmpty()) {
                    main.post {
                        spinnerUpdating = true
                        symbolsList.clear()
                        symbolsList.addAll(loaded)
                        if (::pairSpinner.isInitialized) {
                            pairSpinner.adapter = ArrayAdapter(this, android.R.layout.simple_spinner_dropdown_item, symbolsList)
                            val idx = symbolsList.indexOf(selectedSymbol)
                            if (idx >= 0) pairSpinner.setSelection(idx)
                        }
                        spinnerUpdating = false
                    }
                }
            }
        }
    }

    private fun fetchDashboard() {
        io.execute {
            val res = ApiClient.get(baseUrl, "/api/dashboard?symbol=$selectedSymbol&timeframe=$selectedTimeframe", apiToken)
            main.post {
                if (res.ok) {
                    lastDashboard = res.json
                    applyDashboardJson(res.json)
                } else {
                    connDot.background = roundedBg(redColor, 8)
                    connText.text = "OFFLINE"
                    signalBars.forEach { it.setBackgroundColor(Color.parseColor("#263246")) }
                }
            }
        }
    }

    private fun selectInstrumentRemote(symbol: String) {
        io.execute {
            ApiClient.post(baseUrl, "/api/bridge/select", JSONObject().put("symbol", symbol).put("timeframe", selectedTimeframe), apiToken)
            fetchDashboard()
        }
    }

    private fun postControls(payload: JSONObject) {
        io.execute {
            val res = ApiClient.post(baseUrl, "/api/controls", payload, apiToken)
            main.post {
                if (res.ok) {
                    fetchDashboard()
                } else {
                    if (::feedbackTv.isInitialized) feedbackTv.text = res.error
                    Toast.makeText(this, res.error, Toast.LENGTH_LONG).show()
                    fetchDashboard()
                }
            }
        }
    }

    private fun placeOrder(direction: String) {
        val amt = amountEt.text.toString().toDoubleOrNull() ?: 10.0
        val expMap = listOf(60, 120, 180, 300, 900)
        val exp = expMap.getOrElse(expirySpinner.selectedItemPosition) { 60 }
        feedbackTv.text = "Sending $direction $selectedSymbol..."
        io.execute {
            val res = ApiClient.post(
                baseUrl, "/api/trade",
                JSONObject().put("symbol", selectedSymbol).put("direction", direction).put("amount", amt).put("expiry_seconds", exp),
                apiToken
            )
            main.post {
                if (res.ok) {
                    val t = res.json.optJSONObject("trade")
                    feedbackTv.setTextColor(greenColor)
                    feedbackTv.text = "Executed ${t?.optString("mode")} $direction #${t?.optInt("id")} (${t?.optDouble("latency_ms")}ms)"
                    fetchDashboard()
                } else {
                    feedbackTv.setTextColor(redColor)
                    feedbackTv.text = res.error
                }
            }
        }
    }

    private fun triggerEmergencyStop() {
        io.execute {
            ApiClient.post(baseUrl, "/api/emergency-stop", JSONObject(), apiToken)
            main.post { fetchDashboard() }
        }
    }

    private fun resetEmergencyStop() {
        io.execute {
            ApiClient.post(baseUrl, "/api/emergency-stop/reset", JSONObject(), apiToken)
            main.post { fetchDashboard() }
        }
    }

    // TAB 2: SIGNALS & SCANNER
    private fun buildSignalsAndScannerView() {
        val voteCard = card()
        voteCard.addView(txt("11-Strategy Consensus & REAL/OTC Scanner", 14f, cyanColor, true))
        val body = txt("Loading live scanner…", 12f, mutedColor)
        voteCard.addView(body)
        contentContainer.addView(voteCard)

        io.execute {
            val res = ApiClient.get(baseUrl, "/api/scanner", apiToken)
            main.post {
                if (!res.ok) { body.text = "Offline: ${res.error}"; return@post }
                body.text = "${res.json.optInt("validated_pairs")}/${res.json.optInt("total_pairs")} pairs live (${res.json.optInt("real_pairs")} REAL · ${res.json.optInt("otc_pairs")} OTC)"
                val arr = res.json.optJSONArray("items") ?: JSONArray()
                for (i in 0 until arr.length()) {
                    val it = arr.optJSONObject(i) ?: continue
                    val row = card()
                    val top = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
                    top.addView(txt(it.optString("display_name", it.optString("symbol")), 13f, textColor, true).apply {
                        layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
                    })
                    val sig = it.optString("signal", "WAIT")
                    top.addView(txt(sig, 13f, if (sig == "CALL") greenColor else if (sig == "PUT") redColor else amberColor, true))
                    row.addView(top)
                    row.addView(txt("${it.optString("market_type")} · ${it.optInt("candle_count")} bars · ${it.optString("scan_status").replace("_", " ")}", 10.5f, mutedColor))
                    row.setOnClickListener { _ ->
                        selectedSymbol = it.optString("symbol")
                        selectInstrumentRemote(selectedSymbol)
                        showTab("dashboard")
                    }
                    contentContainer.addView(row)
                }
            }
        }
    }

    // TAB 3: TRADE HISTORY
    private fun buildHistoryView() {
        val header = card()
        header.addView(txt("Trade History", 15f, textColor, true))
        val status = txt("Loading trades…", 11.5f, mutedColor)
        header.addView(status)
        contentContainer.addView(header)

        io.execute {
            val res = ApiClient.get(baseUrl, "/api/trades", apiToken)
            main.post {
                if (!res.ok) { status.text = "Offline: ${res.error}"; return@post }
                val arr = res.json.optJSONArray("items") ?: JSONArray()
                status.text = if (arr.length() == 0) "No executed trades recorded yet." else "Showing ${arr.length()} recent trades"
                for (i in 0 until arr.length()) {
                    val t = arr.optJSONObject(i) ?: continue
                    val c = card()
                    val dir = t.optString("direction")
                    val pnl = t.optDouble("pnl", 0.0)
                    val top = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
                    top.addView(txt("#${t.optInt("id")} ${t.optString("symbol")} · $dir", 13f, if (dir == "CALL") greenColor else redColor, true).apply {
                        layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
                    })
                    top.addView(txt(t.optString("outcome", t.optString("status")), 12f, if (pnl > 0) greenColor else if (pnl < 0) redColor else mutedColor, true))
                    c.addView(top)
                    c.addView(txt("${t.optString("mode")} · ${fmtUsd(t.optDouble("amount"))} · P&L ${if (pnl >= 0) "+" else ""}${fmtUsd(pnl)} · ${t.optString("source")}", 11f, mutedColor))
                    contentContainer.addView(c)
                }
            }
        }
    }

    // TAB 4: ANALYTICS
    private fun buildAnalyticsView() {
        val c = card()
        c.addView(txt("Performance Analytics & Walk-Forward", 15f, cyanColor, true))
        val info = txt("Tap Run Backtest to evaluate out-of-sample metrics on $selectedSymbol.", 11.5f, mutedColor)
        val btn = Button(this).apply {
            text = "Run Walk-Forward Backtest"
            isAllCaps = false
            setTextColor(Color.WHITE)
            background = roundedBg(blueColor, 8)
            setOnClickListener {
                info.text = "Running walk-forward backtest…"
                io.execute {
                    val res = ApiClient.post(baseUrl, "/api/backtest", JSONObject().put("symbol", selectedSymbol), apiToken)
                    main.post {
                        info.text = if (res.ok) {
                            "Total: ${res.json.optInt("total")} | WR: ${res.json.optString("win_rate")}% | Expectancy: ${res.json.optDouble("expectancy")}u | MaxDD: ${res.json.optDouble("max_drawdown")}u"
                        } else res.error
                    }
                }
            }
        }
        c.addView(info)
        c.addView(btn)
        contentContainer.addView(c)

        val aiRecCard = card()
        aiRecCard.addView(txt("AI Parameter Recommendations", 14f, cyanColor, true))
        val recBody = txt("Loading…", 11.5f, mutedColor)
        aiRecCard.addView(recBody)
        contentContainer.addView(aiRecCard)

        io.execute {
            val res = ApiClient.get(baseUrl, "/api/ai/analysis?symbol=$selectedSymbol&timeframe=$selectedTimeframe", apiToken)
            main.post {
                val arr = res.json.optJSONArray("recommendations") ?: JSONArray()
                val sb = StringBuilder()
                for (i in 0 until arr.length()) {
                    val r = arr.optJSONObject(i) ?: continue
                    sb.append("[${r.optString("priority")}] ${r.optString("suggestion")}\n")
                }
                recBody.text = sb.toString().ifBlank { "No recommendations yet." }
            }
        }
    }

    // TAB 5: RISK MANAGER
    private fun buildRiskView() {
        val c = card()
        c.addView(txt("Risk Management (9 Rules)", 15f, cyanColor, true))
        val msg = txt("Loading current limits…", 11f, mutedColor)
        c.addView(msg)
        val fields = linkedMapOf(
            "max_risk_pct" to "Max Risk / Trade (%)",
            "max_trade_amount" to "Max Trade Amount ($)",
            "max_daily_loss" to "Max Daily Loss ($)",
            "max_consecutive_losses" to "Max Consecutive Losses",
            "max_trades_per_day" to "Max Trades / Day",
            "min_payout_pct" to "Min Payout (%)",
            "max_drawdown_pct" to "Max Drawdown (%)",
            "cooldown_after_loss_sec" to "Loss Cooldown (sec)",
            "max_feed_age_sec" to "Stale Feed Limit (sec)"
        )
        val inputs = mutableMapOf<String, EditText>()
        fields.forEach { (key, label) ->
            c.addView(txt(label, 10.5f, mutedColor))
            val et = EditText(this).apply {
                inputType = InputType.TYPE_CLASS_NUMBER or InputType.TYPE_NUMBER_FLAG_DECIMAL
                setTextColor(textColor)
                background = roundedBg(elevColor, 7, lineColor, 1)
                setPadding(dp(10), dp(7), dp(10), dp(7))
            }
            inputs[key] = et
            c.addView(et)
        }
        val martingale = CheckBox(this).apply {
            text = "Allow Martingale (OFF by default)"
            setTextColor(textColor)
        }
        c.addView(martingale)
        val save = Button(this).apply {
            text = "Save Risk Limits"
            isAllCaps = false
            setTextColor(Color.WHITE)
            background = roundedBg(blueColor, 8)
            setOnClickListener {
                val payload = JSONObject()
                inputs.forEach { (k, et) -> et.text.toString().toDoubleOrNull()?.let { payload.put(k, it) } }
                payload.put("martingale_enabled", martingale.isChecked)
                io.execute {
                    val res = ApiClient.post(baseUrl, "/api/risk", payload, apiToken)
                    main.post { msg.text = if (res.ok) "Risk limits saved." else res.error }
                }
            }
        }
        c.addView(save)
        contentContainer.addView(c)

        io.execute {
            val res = ApiClient.get(baseUrl, "/api/risk", apiToken)
            main.post {
                val cfg = res.json.optJSONObject("config") ?: return@post
                inputs.forEach { (k, et) -> et.setText(cfg.optString(k)) }
                martingale.isChecked = cfg.optBoolean("martingale_enabled", false)
                msg.text = "Loaded active backend risk configuration."
            }
        }
    }

    // TAB 6: MORE (Strategies, System Health, Logs)
    private fun buildMoreView() {
        val stratCard = card()
        stratCard.addView(txt("Strategy Manager (11 Modules)", 15f, cyanColor, true))
        val stratList = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        stratCard.addView(stratList)
        contentContainer.addView(stratCard)

        val sysCard = card()
        sysCard.addView(txt("System Health & Backend", 14f, textColor, true))
        val sysTv = txt("Backend: $baseUrl", 11f, mutedColor)
        sysCard.addView(sysTv)
        val settingsBtn = Button(this).apply {
            text = "Configure Backend Connection"
            isAllCaps = false
            setTextColor(Color.WHITE)
            background = roundedBg(blueColor, 8)
            setOnClickListener { showSettingsDialog() }
        }
        sysCard.addView(settingsBtn)
        contentContainer.addView(sysCard)

        io.execute {
            val sr = ApiClient.get(baseUrl, "/api/strategies", apiToken)
            val hr = ApiClient.get(baseUrl, "/api/health", apiToken)
            main.post {
                val arr = sr.json.optJSONArray("strategies") ?: JSONArray()
                for (i in 0 until arr.length()) {
                    val s = arr.optJSONObject(i) ?: continue
                    val id = s.optString("id")
                    val cb = CheckBox(this).apply {
                        text = "${s.optString("name")} (w=${s.optDouble("weight")})"
                        setTextColor(textColor)
                        isChecked = s.optBoolean("enabled", true)
                        setOnCheckedChangeListener { _, checked ->
                            io.execute {
                                ApiClient.post(baseUrl, "/api/strategies", JSONObject().put("id", id).put("enabled", checked), apiToken)
                            }
                        }
                    }
                    stratList.addView(cb)
                }
                if (hr.ok) {
                    val mods = hr.json.optJSONObject("modules")
                    sysTv.text = "v${hr.json.optString("version")} · $baseUrl\nMode: ${hr.json.optString("execution_mode")} · Live Locked: ${!hr.json.optBoolean("live_env_enabled")}\nMarket Data: ${mods?.optString("market_data")}"
                } else {
                    sysTv.text = "Offline: ${hr.error}"
                }
            }
        }
    }

    private fun showSettingsDialog() {
        val box = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(18), dp(14), dp(18), dp(8))
        }
        box.addView(txt("Backend URL (no broker credentials stored in APK):", 12f, mutedColor))
        val urlEt = EditText(this).apply {
            setText(baseUrl)
            hint = "http://10.0.2.2:8765"
        }
        box.addView(urlEt)
        box.addView(txt("Optional Backend API Token:", 12f, mutedColor))
        val tokEt = EditText(this).apply {
            setText(apiToken)
            hint = "Leave blank for local server"
        }
        box.addView(tokEt)

        AlertDialog.Builder(this)
            .setTitle("Terminal Settings")
            .setView(box)
            .setPositiveButton("Save") { _, _ ->
                baseUrl = urlEt.text.toString()
                apiToken = tokEt.text.toString()
                loadInstruments()
                fetchDashboard()
                Toast.makeText(this, "Saved backend settings", Toast.LENGTH_SHORT).show()
            }
            .setNeutralButton("Reset Demo $10k") { _, _ ->
                io.execute {
                    ApiClient.post(baseUrl, "/api/demo/reset", JSONObject().put("balance", 10000.0), apiToken)
                    main.post { fetchDashboard() }
                }
            }
            .setNegativeButton("Cancel", null)
            .show()
    }
}
