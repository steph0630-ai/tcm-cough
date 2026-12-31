package com.tcmcough.app.data

import com.google.gson.annotations.SerializedName

data class ApiResponse<T>(
    val code: Int,
    val message: String,
    val data: T?
)

data class PreconsultReq(
    val text: String,
    @SerializedName("device_id") val deviceId: String,
    @SerializedName("use_llm") val useLlm: Boolean = true,
    val name: String = "",
    val sex: String = "",
    val age: String = ""
)

data class Evidence(
    val symptom: String,
    val type: String,
    val weight: Double
)

data class TopItem(
    @SerializedName("syndrome_id") val syndromeId: String?,
    val syndrome: String,
    val score: Double,
    val evidence: List<Evidence> = emptyList(),
    val conflict: Boolean = false,
    @SerializedName("conflict_pairs") val conflictPairs: List<List<String>> = emptyList(),
    val treatment: String = "",
    val formula: String = "",
    val herbs: List<String> = emptyList(),
    val differentiate: String = ""
)

data class PreconsultData(
    val blocked: Boolean = false,
    @SerializedName("risk_reason") val riskReason: String? = null,
    val advice: String? = null,
    @SerializedName("preconsult_id") val preconsultId: String? = null,
    val code: String? = null,
    @SerializedName("qr_text") val qrText: String? = null,
    val matched: List<String> = emptyList(),
    val unmatched: List<String> = emptyList(),
    val top: List<TopItem> = emptyList(),
    val conflicts: List<List<String>> = emptyList(),
    @SerializedName("disclaimer") val disclaimer: String = ""
)

data class StatusData(
    @SerializedName("preconsult_id") val preconsultId: String?,
    val code: String?,
    val status: String,
    val matched: List<String> = emptyList(),
    @SerializedName("created_at") val createdAt: String = ""
)
