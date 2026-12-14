package com.villacomputer.app

import com.villacomputer.app.data.ApiClient
import com.villacomputer.app.data.HealthReplyFailure
import com.villacomputer.app.data.readBackendHealth
import java.net.InetAddress
import java.net.ServerSocket
import java.net.Socket
import java.net.SocketTimeoutException
import java.net.Proxy
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.Protocol
import okhttp3.Request
import okhttp3.Response
import okhttp3.ResponseBody.Companion.toResponseBody
import org.junit.Assert.*
import org.junit.Test

class BackendHealthHttpTest {
    private val healthy = """{"ok":true,"service":"VillaComputer Backend","schema_version":"1.3","capabilities":{}}"""

    private fun response(code: Int, type: String, data: String): Response =
        Response.Builder().code(code).message("fixture").protocol(Protocol.HTTP_1_1)
            .request(ApiClient.healthRequest("https://example.test/"))
            .body(data.toResponseBody(type.toMediaType())).build()

    @Test fun acceptsJsonWithCharsetAndExactByteLimit() {
        val boundary = healthy.padEnd(65536)
        response(200, "application/json; charset=utf-8", boundary).use {
            assertEquals("1.3", readBackendHealth(it).schemaVersion)
        }
    }

    @Test fun rejectsHtmlTruncatedJsonAndOversizedJson() {
        for ((type, data, message) in listOf(
            Triple("text/html", "<html>Server error</html>", "keine JSON"),
            Triple("application/json", healthy.dropLast(1), "unvollständig"),
            Triple("application/json", healthy.padEnd(65537), "64 KiB"),
        )) {
            response(200, type, data).use {
                val failure = assertThrows(HealthReplyFailure::class.java) { readBackendHealth(it) }
                assertTrue(failure.message.orEmpty().contains(message))
            }
        }
    }

    @Test fun doesNotUseServerErrorBodyAsUserMessage() {
        response(503, "application/json", """{"error":"interner Diagnoseinhalt"}""").use {
            val failure = assertThrows(HealthReplyFailure::class.java) { readBackendHealth(it) }
            assertEquals("Verbindungstest: HTTP 503.", failure.message)
        }
    }

    private fun send(socket: Socket, status: String, extraHeader: String = "") {
        socket.soTimeout = 3000
        val input = socket.getInputStream().bufferedReader(Charsets.US_ASCII)
        while (true) {
            val line = input.readLine() ?: error("No complete HTTP request")
            if (line.isEmpty()) break
        }
        val response = "HTTP/1.1 $status\r\nContent-Length: 0\r\nConnection: close\r\n$extraHeader\r\n"
        socket.getOutputStream().apply {
            write(response.toByteArray(Charsets.US_ASCII))
            flush()
        }
    }

    @Test fun actualLoopbackRedirectDoesNotTriggerSecondRequest() {
        val executor = Executors.newSingleThreadExecutor()
        try {
            ServerSocket(0, 2, InetAddress.getByName("127.0.0.1")).use { server ->
                server.soTimeout = 3000
                val secondRequest = executor.submit<Boolean> {
                    server.accept().use { send(it, "302 Found", "Location: /target\r\n") }
                    server.soTimeout = 1000
                    try {
                        server.accept().use { send(it, "200 OK") }
                        true
                    } catch (e: SocketTimeoutException) {
                        false
                    }
                }
                // Plain HTTP only in a local fixture; production healthRequest requires HTTPS.
                val req = Request.Builder().url("http://127.0.0.1:${server.localPort}/health").build()
                ApiClient.http.newBuilder().proxy(Proxy.NO_PROXY).build().newCall(req).execute().use {
                    assertEquals(302, it.code)
                    val failure = assertThrows(HealthReplyFailure::class.java) { readBackendHealth(it) }
                    assertTrue(failure.message.orEmpty().contains("leitet weiter"))
                }
                assertFalse(secondRequest.get(5, TimeUnit.SECONDS))
            }
        } finally {
            executor.shutdownNow()
        }
    }
}
