package com.villacomputer.app

import com.villacomputer.app.data.ApiClient
import com.villacomputer.app.data.connectionFailureMessage
import com.villacomputer.app.data.HealthReplyFailure
import com.villacomputer.app.data.readBackendHealth
import java.net.InetAddress
import java.net.ServerSocket
import java.net.Socket
import java.net.SocketTimeoutException
import java.net.Proxy
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import java.io.IOException
import java.util.concurrent.CountDownLatch
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.cancelAndJoin
import kotlinx.coroutines.launch
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeout
import okhttp3.Call
import okhttp3.EventListener
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okhttp3.mockwebserver.SocketPolicy
import okhttp3.tls.HandshakeCertificates
import okhttp3.tls.HeldCertificate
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
            assertEquals("HTTP 503 · Dienst vorübergehend nicht verfügbar. Später erneut prüfen.", failure.message)
        }
    }

    @Test fun givesSafeRecoveryHintsForTypicalHttpFailures() {
        for ((code, hint) in mapOf(202 to "Unerwartete", 401 to "Zugriff", 403 to "Zugriff",
            404 to "Statusroute", 429 to "Anfragen", 502 to "Gateway", 503 to "Dienst", 504 to "Gateway")) {
            response(code, "text/html", "private details").newBuilder().header("Retry-After", "90").build().use {
                val message = assertThrows(HealthReplyFailure::class.java) { readBackendHealth(it) }.message.orEmpty()
                assertTrue(message.contains("HTTP $code"))
                assertTrue(message.contains(hint))
                assertFalse(message.contains("private details"))
                if (code == 429 || code == 503) assertTrue(message.contains("90 Sekunden"))
            }
        }
        response(503, "text/html", "").newBuilder().header("Retry-After", "private details").build().use {
            val message = assertThrows(HealthReplyFailure::class.java) { readBackendHealth(it) }.message.orEmpty()
            assertTrue(message.contains("Später erneut"))
            assertFalse(message.contains("private details"))
        }
    }

    @Test fun transportErrorsDoNotExposeRawDetails() {
        for ((error, hint) in listOf(
            java.net.UnknownHostException("private details") to "Servername",
            SocketTimeoutException("private details") to "Zeitüberschreitung",
            java.net.ConnectException("private details") to "Port",
            javax.net.ssl.SSLException("private details") to "Zertifikat",
        )) {
            val message = connectionFailureMessage(error)
            assertTrue(message.contains(hint))
            assertFalse(message.contains("private details"))
        }
    }

    private fun localTlsServer(block: (MockWebServer, HandshakeCertificates) -> Unit) {
        val loopback = InetAddress.getByName("127.0.0.1")
        val cert = HeldCertificate.Builder().addSubjectAlternativeName("127.0.0.1").build()
        val serverTls = HandshakeCertificates.Builder().heldCertificate(cert).build()
        val clientTls = HandshakeCertificates.Builder().addTrustedCertificate(cert.certificate).build()
        MockWebServer().use { server ->
            server.useHttps(serverTls.sslSocketFactory(), false)
            server.start(loopback, 0)
            block(server, clientTls)
        }
    }

    @Test fun activeHealthCancellationCancelsTheNetworkCall() {
        localTlsServer { server, tls ->
            server.enqueue(MockResponse().setSocketPolicy(SocketPolicy.NO_RESPONSE))
            val networkEnded = CountDownLatch(1)
            val client = ApiClient.http.newBuilder().proxy(Proxy.NO_PROXY)
                .sslSocketFactory(tls.sslSocketFactory(), tls.trustManager)
                .readTimeout(20, TimeUnit.SECONDS)
                .eventListener(object : EventListener() {
                    override fun callFailed(call: Call, ioe: IOException) {
                        if (call.isCanceled()) networkEnded.countDown()
                    }
                }).build()
            runBlocking {
                val job = launch { ApiClient.checkHealth("https://127.0.0.1:${server.port}/", client) }
                assertNotNull(withContext(Dispatchers.IO) { server.takeRequest(5, TimeUnit.SECONDS) })
                withTimeout(5_000) { job.cancelAndJoin() }
                assertTrue(job.isCancelled)
                assertTrue("The underlying HTTP call must be cancelled",
                    withContext(Dispatchers.IO) { networkEnded.await(5, TimeUnit.SECONDS) })
            }
        }
    }

    @Test fun uncancelledHealthParsesJsonWithoutSendingCredentials() {
        localTlsServer { server, tls ->
            server.enqueue(MockResponse().setHeader("Content-Type", "application/json").setBody(healthy))
            val client = ApiClient.http.newBuilder().proxy(Proxy.NO_PROXY)
                .sslSocketFactory(tls.sslSocketFactory(), tls.trustManager).build()
            runBlocking {
                assertEquals("1.3", withTimeout(5_000) {
                    ApiClient.checkHealth("https://127.0.0.1:${server.port}/", client)
                }.schemaVersion)
            }
            val request = requireNotNull(server.takeRequest(5, TimeUnit.SECONDS))
            assertEquals("GET", request.method)
            assertNull(request.getHeader("Authorization"))
        }
    }

    @Test fun activeJsonPostCancellationCancelsTheNetworkCall() {
        localTlsServer { server, tls ->
            server.enqueue(MockResponse().setSocketPolicy(SocketPolicy.NO_RESPONSE))
            val networkEnded = CountDownLatch(1)
            val client = ApiClient.http.newBuilder().proxy(Proxy.NO_PROXY)
                .sslSocketFactory(tls.sslSocketFactory(), tls.trustManager)
                .readTimeout(20, TimeUnit.SECONDS)
                .eventListener(object : EventListener() {
                    override fun callFailed(call: Call, ioe: IOException) {
                        if (call.isCanceled()) networkEnded.countDown()
                    }
                }).build()
            runBlocking {
                val job = launch {
                    ApiClient.postJsonWithClient("https://127.0.0.1:${server.port}/",
                        "/api/v1/tasks", """{"fixture":"local"}""", "synthetic-token", client)
                }
                val request = withContext(Dispatchers.IO) { server.takeRequest(5, TimeUnit.SECONDS) }
                assertEquals("POST", requireNotNull(request).method)
                withTimeout(5_000) { job.cancelAndJoin() }
                assertTrue(job.isCancelled)
                assertTrue("The underlying POST call must be cancelled",
                    withContext(Dispatchers.IO) { networkEnded.await(5, TimeUnit.SECONDS) })
            }
        }
    }

    @Test fun uncancelledJsonPostPreservesRequestAndResponse() {
        localTlsServer { server, tls ->
            server.enqueue(MockResponse().setHeader("Content-Type", "application/json").setBody("""{"ok":true}"""))
            val body = """{"fixture":"local"}"""
            val client = ApiClient.http.newBuilder().proxy(Proxy.NO_PROXY)
                .sslSocketFactory(tls.sslSocketFactory(), tls.trustManager).build()
            runBlocking {
                assertEquals("""{"ok":true}""", withTimeout(5_000) {
                    ApiClient.postJsonWithClient("https://127.0.0.1:${server.port}/",
                        "/api/v1/tasks", body, "synthetic-token", client)
                })
            }
            val request = requireNotNull(server.takeRequest(5, TimeUnit.SECONDS))
            assertEquals("POST", request.method)
            assertEquals("/api.php?route=%2Fapi%2Fv1%2Ftasks", request.path)
            assertEquals("Bearer synthetic-token", request.getHeader("Authorization"))
            assertTrue(request.getHeader("Content-Type").orEmpty().startsWith("application/json"))
            assertEquals(body, request.body.readUtf8())
        }
    }

    @Test fun activeDashboardGetCancellationCancelsTheNetworkCall() {
        localTlsServer { server, tls ->
            server.enqueue(MockResponse().setSocketPolicy(SocketPolicy.NO_RESPONSE))
            val networkEnded = CountDownLatch(1)
            val client = ApiClient.http.newBuilder().proxy(Proxy.NO_PROXY)
                .sslSocketFactory(tls.sslSocketFactory(), tls.trustManager)
                .readTimeout(20, TimeUnit.SECONDS)
                .eventListener(object : EventListener() {
                    override fun callFailed(call: Call, ioe: IOException) {
                        if (call.isCanceled()) networkEnded.countDown()
                    }
                }).build()
            runBlocking {
                val job = launch {
                    ApiClient.getJsonWithClient("https://127.0.0.1:${server.port}/",
                        "/api/v1/state", "synthetic-token", client)
                }
                val request = withContext(Dispatchers.IO) { server.takeRequest(5, TimeUnit.SECONDS) }
                assertEquals("GET", requireNotNull(request).method)
                withTimeout(5_000) { job.cancelAndJoin() }
                assertTrue(job.isCancelled)
                assertTrue("The underlying Dashboard GET must be cancelled",
                    withContext(Dispatchers.IO) { networkEnded.await(5, TimeUnit.SECONDS) })
            }
        }
    }

    @Test fun uncancelledDashboardGetPreservesHeadersAndSafeHttpErrors() {
        localTlsServer { server, tls ->
            val base = "https://127.0.0.1:${server.port}/"
            val client = ApiClient.http.newBuilder().proxy(Proxy.NO_PROXY)
                .sslSocketFactory(tls.sslSocketFactory(), tls.trustManager).build()
            server.enqueue(MockResponse().setBody("""{"ok":true}"""))
            server.enqueue(MockResponse().setResponseCode(503).setBody("""{"error":"Bearer pretend-value"}"""))
            runBlocking {
                assertEquals("""{"ok":true}""", withTimeout(5_000) {
                    ApiClient.getJsonWithClient(base, "/api/v1/state", "synthetic-token", client)
                })
            }
            val request = requireNotNull(server.takeRequest(5, TimeUnit.SECONDS))
            assertEquals("GET", request.method)
            assertEquals("/api.php?route=%2Fapi%2Fv1%2Fstate", request.path)
            assertEquals("Bearer synthetic-token", request.getHeader("Authorization"))
            assertEquals("application/json", request.getHeader("Accept"))
            val failure = assertThrows(IOException::class.java) {
                runBlocking {
                    withTimeout(5_000) { ApiClient.getJsonWithClient(base, "/api/v1/state", null, client) }
                }
            }
            assertTrue(failure.message.orEmpty().startsWith("HTTP 503:"))
            assertFalse(failure.message.orEmpty().contains("pretend-value"))
            assertNull(requireNotNull(server.takeRequest(5, TimeUnit.SECONDS)).getHeader("Authorization"))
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
