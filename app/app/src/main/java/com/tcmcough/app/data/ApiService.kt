package com.tcmcough.app.data

import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.POST
import retrofit2.http.Path

interface ApiService {
    @POST("preconsult")
    suspend fun preconsult(@Body req: PreconsultReq): ApiResponse<PreconsultData>

    @GET("preconsult/{code}")
    suspend fun status(@Path("code") code: String): ApiResponse<StatusData>

    @GET("health")
    suspend fun health(): ApiResponse<Map<String, String>>
}
