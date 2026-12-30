package com.example.data.local

import android.content.Context
import androidx.room.Database
import androidx.room.Room
import androidx.room.RoomDatabase

@Database(
    entities = [CachedMessageEntity::class, MessageEditHistoryEntity::class],
    version = 1,
    exportSchema = false
)
abstract class HaikuDatabase : RoomDatabase() {
    abstract fun cachedMessageDao(): CachedMessageDao

    companion object {
        @Volatile
        private var INSTANCE: HaikuDatabase? = null

        fun getInstance(context: Context): HaikuDatabase {
            return INSTANCE ?: synchronized(this) {
                INSTANCE ?: Room.databaseBuilder(
                    context.applicationContext,
                    HaikuDatabase::class.java,
                    "haikugram_archive.db"
                ).fallbackToDestructiveMigration(dropAllTables = true).build().also {
                    INSTANCE = it
                }
            }
        }
    }
}
