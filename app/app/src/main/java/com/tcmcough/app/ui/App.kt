package com.tcmcough.app.ui

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AssistChip
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.tcmcough.app.data.PreconsultData
import com.tcmcough.app.data.TopItem
import com.tcmcough.app.util.QrUtil

private val TcmColorScheme = lightColorScheme(
    primary = Color(0xFF2E7D6B),
    onPrimary = Color.White,
    primaryContainer = Color(0xFFD5EFE7),
    onPrimaryContainer = Color(0xFF0B3B30),
    error = Color(0xFFB3261E)
)

private val EXAMPLES = listOf(
    "风寒示例" to "咳嗽声重，气急，咽痒，痰白清稀，鼻塞流清涕，恶寒无汗，舌苔薄白，脉浮紧",
    "风热示例" to "咳嗽频剧，喉燥咽痛，痰黄稠，咯痰不爽，口渴，身热恶风，舌苔薄黄，脉浮数",
    "风燥示例" to "干咳，连声作呛，喉痒，咽喉干痛，痰少而黏，唇鼻干燥，微寒身热"
)

@Composable
fun TcmCoughApp(vm: MainViewModel) {
    val state by vm.state.collectAsStateWithLifecycle()
    MaterialTheme(colorScheme = TcmColorScheme) {
        Surface(modifier = Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) {
            if (state.result == null) {
                InputScreen(state = state, onSubmit = vm::submit)
            } else {
                BackHandler { vm.reset() }
                ResultScreen(
                    data = state.result,
                    state = state,
                    onRefreshStatus = vm::refreshStatus,
                    onReset = vm::reset
                )
            }
        }
    }
}

@Composable
private fun InputScreen(state: UiState, onSubmit: (String, String, String, String) -> Unit) {
    var text by remember { mutableStateOf("") }
    var name by remember { mutableStateOf("") }
    var sex by remember { mutableStateOf("男") }
    var age by remember { mutableStateOf("") }
    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(20.dp)
    ) {
        Text("中医咳嗽预问诊", fontSize = 24.sp, fontWeight = FontWeight.Bold, color = MaterialTheme.colorScheme.primary)
        Spacer(Modifier.height(4.dp))
        Text(
            "请填写基本信息，并用您自己的话描述咳嗽情况：咳嗽声音、痰的颜色与多少、怕冷还是怕热、口干与否、舌苔与脉象等。",
            fontSize = 13.sp,
            color = MaterialTheme.colorScheme.onSurfaceVariant
        )
        Spacer(Modifier.height(14.dp))

        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
            OutlinedTextField(
                value = name,
                onValueChange = { name = it },
                modifier = Modifier.weight(1f),
                singleLine = true,
                label = { Text("姓名") },
                placeholder = { Text("选填") }
            )
            OutlinedTextField(
                value = age,
                onValueChange = { age = it },
                modifier = Modifier.weight(0.8f),
                singleLine = true,
                label = { Text("年龄") },
                placeholder = { Text("如 35") }
            )
        }
        Spacer(Modifier.height(8.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
            Text("性别：", fontSize = 13.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
            AssistChip(onClick = { sex = "男" }, label = { Text(if (sex == "男") "✓ 男" else "男", fontSize = 12.sp) })
            AssistChip(onClick = { sex = "女" }, label = { Text(if (sex == "女") "✓ 女" else "女", fontSize = 12.sp) })
        }
        Spacer(Modifier.height(12.dp))

        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            EXAMPLES.forEach { (label, example) ->
                AssistChip(onClick = { text = example }, label = { Text(label, fontSize = 12.sp) })
            }
        }
        Spacer(Modifier.height(12.dp))

        OutlinedTextField(
            value = text,
            onValueChange = { text = it },
            modifier = Modifier.fillMaxWidth(),
            minLines = 5,
            maxLines = 10,
            placeholder = { Text("例如：咳嗽三天了，痰是白色稀的，怕冷，不出汗……") }
        )
        if (state.error != null) {
            Spacer(Modifier.height(8.dp))
            Text(state.error, color = MaterialTheme.colorScheme.error, fontSize = 13.sp)
        }
        Spacer(Modifier.height(16.dp))

        Button(
            onClick = { onSubmit(text, name, sex, age) },
            enabled = !state.loading,
            modifier = Modifier.fillMaxWidth()
        ) {
            if (state.loading) {
                CircularProgressIndicator(
                    modifier = Modifier.size(18.dp),
                    strokeWidth = 2.dp,
                    color = MaterialTheme.colorScheme.onPrimary
                )
                Spacer(Modifier.size(8.dp))
                Text("正在分析…")
            } else {
                Text("提交预问诊")
            }
        }
        Spacer(Modifier.height(20.dp))
        Text(
            "本结果仅供学习研究参考，不能替代医师面诊",
            fontSize = 12.sp,
            color = MaterialTheme.colorScheme.outline,
            modifier = Modifier.fillMaxWidth(),
            textAlign = TextAlign.Center
        )
    }
}

@Composable
private fun ResultScreen(data: PreconsultData, state: UiState, onRefreshStatus: () -> Unit, onReset: () -> Unit) {
    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(20.dp)
    ) {
        if (data.blocked) {
            BlockedCard(data, onReset)
            return@Column
        }

        Text("预问诊已提交", fontSize = 22.sp, fontWeight = FontWeight.Bold, color = MaterialTheme.colorScheme.primary)
        Spacer(Modifier.height(12.dp))

        Card(modifier = Modifier.fillMaxWidth()) {
            Column(
                modifier = Modifier.fillMaxWidth().padding(16.dp),
                horizontalAlignment = Alignment.CenterHorizontally
            ) {
                Text("向医生出示以下单号或二维码", fontSize = 13.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                Spacer(Modifier.height(8.dp))
                Text(
                    data.code ?: "------",
                    fontSize = 40.sp,
                    fontWeight = FontWeight.Bold,
                    letterSpacing = 8.sp,
                    color = MaterialTheme.colorScheme.primary
                )
                Spacer(Modifier.height(12.dp))
                val qrBitmap = remember(data.qrText) { data.qrText?.let { QrUtil.generate(it) } }
                if (qrBitmap != null) {
                    Image(bitmap = qrBitmap.asImageBitmap(), contentDescription = "预问诊二维码", modifier = Modifier.size(200.dp))
                }
                state.statusText?.let {
                    Spacer(Modifier.height(8.dp))
                    Text(it, fontSize = 13.sp, color = MaterialTheme.colorScheme.onSurfaceVariant, textAlign = TextAlign.Center)
                }
                TextButton(onClick = onRefreshStatus) { Text("刷新接诊状态") }
            }
        }

        Spacer(Modifier.height(16.dp))
        Text("已识别症状", fontSize = 15.sp, fontWeight = FontWeight.SemiBold)
        Spacer(Modifier.height(6.dp))
        Text(
            if (data.matched.isEmpty()) "未识别到标准症状" else data.matched.joinToString(" · "),
            fontSize = 14.sp
        )
        if (data.unmatched.isNotEmpty()) {
            Spacer(Modifier.height(6.dp))
            Text(
                "未匹配片段：${data.unmatched.joinToString("、")}",
                fontSize = 13.sp,
                color = MaterialTheme.colorScheme.outline
            )
        }

        Spacer(Modifier.height(16.dp))
        Text("可能证型（Top-3）", fontSize = 15.sp, fontWeight = FontWeight.SemiBold)
        data.top.forEachIndexed { index, item ->
            Spacer(Modifier.height(10.dp))
            TopCard(item, isFirst = index == 0)
        }
        if (data.conflicts.isNotEmpty()) {
            Spacer(Modifier.height(10.dp))
            Text(
                "提示：描述中存在互斥证据（${data.conflicts.joinToString("；") { it.joinToString(" / ") }}），结论供参考。",
                fontSize = 12.sp,
                color = MaterialTheme.colorScheme.error
            )
        }

        Spacer(Modifier.height(16.dp))
        Text(data.disclaimer, fontSize = 12.sp, color = MaterialTheme.colorScheme.outline)
        Spacer(Modifier.height(12.dp))
        Button(onClick = onReset, modifier = Modifier.fillMaxWidth()) { Text("重新填写") }
    }
}

@Composable
private fun BlockedCard(data: PreconsultData, onReset: () -> Unit) {
    Card(
        modifier = Modifier.fillMaxWidth(),
        colors = CardDefaults.cardColors(containerColor = Color(0xFFFFEBEE))
    ) {
        Column(modifier = Modifier.padding(20.dp)) {
            Text("建议立即就医", fontSize = 22.sp, fontWeight = FontWeight.Bold, color = Color(0xFFB3261E))
            Spacer(Modifier.height(10.dp))
            Text("检测到急症信号：${data.riskReason ?: "高风险症状"}", fontSize = 15.sp, color = Color(0xFFB3261E))
            Spacer(Modifier.height(8.dp))
            Text(data.advice ?: "请及时前往医院就诊。", fontSize = 14.sp)
            Spacer(Modifier.height(16.dp))
            Button(onClick = onReset) { Text("返回修改") }
        }
    }
}

@Composable
private fun TopCard(item: TopItem, isFirst: Boolean) {
    Card(
        modifier = Modifier.fillMaxWidth(),
        colors = if (isFirst) CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.primaryContainer)
        else CardDefaults.cardColors()
    ) {
        Column(modifier = Modifier.padding(14.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(item.syndrome, fontWeight = FontWeight.Bold, fontSize = 16.sp, modifier = Modifier.weight(1f))
                Text("${"%.1f".format(item.score * 100)}%", fontWeight = FontWeight.Bold)
            }
            if (item.evidence.isNotEmpty()) {
                Spacer(Modifier.height(6.dp))
                Text(
                    item.evidence.joinToString("；") { "${it.type}·${it.symptom}×${it.weight}" },
                    fontSize = 12.sp,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
            }
            if (item.conflict) {
                Spacer(Modifier.height(4.dp))
                Text("存在互斥证据，请医生重点审核", fontSize = 12.sp, color = MaterialTheme.colorScheme.error)
            }
            Spacer(Modifier.height(8.dp))
            Text("治法：${item.treatment}", fontSize = 13.sp)
            Text("方剂：${item.formula}", fontSize = 13.sp)
            if (item.herbs.isNotEmpty()) Text("中药：${item.herbs.joinToString("、")}", fontSize = 13.sp)
            if (item.differentiate.isNotBlank()) {
                Spacer(Modifier.height(4.dp))
                Text(item.differentiate, fontSize = 12.sp, color = MaterialTheme.colorScheme.outline)
            }
        }
    }
}
