package com.tcmcough.app.ui

import android.app.Application
import android.provider.Settings
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.tcmcough.app.data.ApiClient
import com.tcmcough.app.data.PreconsultData
import com.tcmcough.app.data.PreconsultReq
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import java.net.ConnectException
import java.net.SocketTimeoutException
import java.net.UnknownHostException

data class UiState(
    val loading: Boolean = false,
    val result: PreconsultData? = null,
    val error: String? = null,
    val statusText: String? = null
)

class MainViewModel(app: Application) : AndroidViewModel(app) {

    private val _state = MutableStateFlow(UiState())
    val state: StateFlow<UiState> = _state.asStateFlow()

    private val deviceId: String by lazy {
        Settings.Secure.getString(getApplication<Application>().contentResolver, Settings.Secure.ANDROID_ID)
            ?: "android-unknown"
    }

    fun submit(text: String, name: String = "", sex: String = "", age: String = "") {
        val trimmed = text.trim()
        if (trimmed.isEmpty()) {
            _state.value = UiState(error = "请先描述您的咳嗽症状")
            return
        }
        if (trimmed.length > 2000) {
            _state.value = UiState(error = "症状描述请控制在 2000 字以内")
            return
        }
        viewModelScope.launch {
            _state.value = UiState(loading = true)
            try {
                val resp = ApiClient.service.preconsult(
                    PreconsultReq(
                        text = trimmed,
                        deviceId = deviceId,
                        name = name.trim(),
                        sex = sex.trim(),
                        age = age.trim()
                    )
                )
                val data = resp.data
                if (resp.code == 0 && data != null) {
                    _state.value = UiState(result = data)
                } else {
                    _state.value = UiState(error = resp.message.ifBlank { "请求失败，请稍后重试" })
                }
            } catch (e: Exception) {
                _state.value = UiState(error = friendlyError(e))
            }
        }
    }

    fun refreshStatus() {
        val code = _state.value.result?.code ?: return
        viewModelScope.launch {
            try {
                val resp = ApiClient.service.status(code)
                val status = resp.data?.status
                _state.value = _state.value.copy(
                    statusText = when (status) {
                        "pending" -> "待接诊：请将单号或二维码出示给医生"
                        "accepted" -> "已接诊：医生正在审核"
                        "archived" -> "已归档：医生已完成审核"
                        else -> resp.message
                    }
                )
            } catch (e: Exception) {
                _state.value = _state.value.copy(statusText = "查询失败：${friendlyError(e)}")
            }
        }
    }

    fun reset() {
        _state.value = UiState()
    }

    private fun friendlyError(e: Exception): String = when (e) {
        is UnknownHostException, is ConnectException -> "后端不可用，请确认服务已启动且网络可达"
        is SocketTimeoutException -> "请求超时，请稍后重试"
        else -> "请求失败：${e.message ?: "未知错误"}"
    }
}
