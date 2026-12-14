package com.villacomputer.app

import com.sun.net.httpserver.HttpServer
import com.villacomputer.app.data.ApiClient
import com.villacomputer.app.data.HealthReplyFailure
import com.villacomputer.app.data.readBackendHealth
import java.net.InetSocketAddress
import java.net.Proxy
import java.util.concurrent.atomic.AtomicInteger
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

    @Test fun actualLoopbackRedirectDoesNotTriggerSecondRequest() {
        val targetRequests = AtomicInteger()
        val server = HttpServer.create(InetSocketAddress("127.0.0.1", 0), 0)
        server.createContext("/health") { exchange ->
            exchange.responseHeaders.add("Location", "/target")
            exchange.sendResponseHeaders(302, -1)
            exchange.close()
        }
        server.createContext("/target") { exchange ->
            targetRequests.incrementAndGet()
            exchange.sendResponseHeaders(200, -1)
            exchange.close()
        }
        server.start()
        try {
            // HTTP here only exercises OkHttp's redirect policy on a real local fixture.
            val req = Request.Builder().url("http://127.0.0.1:${server.address.port}/health").build()
            ApiClient.http.newBuilder().proxy(Proxy.NO_PROXY).build().newCall(req).execute().use {
                assertEquals(302, it.code)
                val failure = assertThrows(HealthReplyFailure::class.java) { readBackendHealth(it) }
                assertTrue(failure.message.orEmpty().contains("leitet weiter"))
            }
            assertEquals(0, targetRequests.get())
        } finally {
            server.stop(0)
        }
    }
}
