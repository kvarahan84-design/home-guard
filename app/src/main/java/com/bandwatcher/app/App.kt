package com.bandwatcher.app

import android.app.Application
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities
import android.net.NetworkRequest

class App : Application() {
    override fun onCreate() {
        super.onCreate()
        History(this).recordInterrupted()
        stayOnWifi()
    }

    /**
     * Keep the app's traffic on Wi-Fi even when Wi-Fi has no internet (during a reboot
     * Android would otherwise switch to mobile data and lose the plugs). Re-binds each
     * time Wi-Fi comes back, because it returns as a new network.
     */
    private fun stayOnWifi() {
        val connectivity = getSystemService(ConnectivityManager::class.java)
        val wifi = NetworkRequest.Builder()
            .addTransportType(NetworkCapabilities.TRANSPORT_WIFI)
            .build()
        connectivity.registerNetworkCallback(wifi, object : ConnectivityManager.NetworkCallback() {
            override fun onAvailable(network: Network) {
                connectivity.bindProcessToNetwork(network)
            }

            override fun onLost(network: Network) {
                if (connectivity.boundNetworkForProcess == network) {
                    connectivity.bindProcessToNetwork(null)
                }
            }
        })
    }
}
