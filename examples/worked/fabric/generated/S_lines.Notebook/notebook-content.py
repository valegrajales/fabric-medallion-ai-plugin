# Fabric notebook source

# METADATA ********************

# META {
# META   "kernel_info": {
# META     "name": "synapse_pyspark"
# META   },
# META   "dependencies": {
# META     "lakehouse": {
# META       "default_lakehouse": "{{lakehouse}}",
# META       "default_lakehouse_name": "{{lakehouse_name}}",
# META       "default_lakehouse_workspace_id": "{{workspace}}"
# META     }
# META   }
# META }

# CELL ********************

spark.conf.set("spark.sql.ansi.enabled", "true")
df = spark.sql("SELECT CAST(a.`LineId` AS int) AS `LineId`, CAST(UPPER(TRIM(a.`ChannelCode`)) AS string) AS `ChannelCode`, CAST(a.`NetAmount` AS decimal(19,4)) AS `NetAmount`, CAST(a.`Currency` AS string) AS `Currency`, CAST(a.`Status` AS string) AS `Status`, CAST(a.`BusinessDate` AS date) AS `BusinessDate`, 's001' AS mb_batch FROM `mb_bronze_lines_1d1b5486bf3d7a09` a WHERE a.`mb_batch` = 's001'")
df.write.format("delta").mode("overwrite").saveAsTable("mb_silver_lines_e3ed7864d457ff73_candidate")

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

