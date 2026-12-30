package com.example

import android.app.Application
import com.example.data.local.HaikuDatabase
import com.example.data.local.HaikuPreferences
import com.example.data.repository.MessageArchiveRepository
import com.example.data.tdlib.TdLibClientManager

class HaikuGramApp : Application() {

    lateinit var database: HaikuDatabase
        private set

    lateinit var preferences: HaikuPreferences
        private set

    lateinit var archiveRepository: MessageArchiveRepository
        private set

    lateinit var tdLibManager: TdLibClientManager
        private set

    override fun onCreate() {
        super.onCreate()
        database = HaikuDatabase.getInstance(this)
        preferences = HaikuPreferences(this)
        archiveRepository = MessageArchiveRepository(database.cachedMessageDao())
        tdLibManager = TdLibClientManager(this, archiveRepository, preferences)
    }
}
