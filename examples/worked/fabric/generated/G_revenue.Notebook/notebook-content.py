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
if spark.sql("SELECT `ChannelCode` FROM `mb_silver_channel_3345ca77339c8a23` WHERE mb_batch = 's001' GROUP BY `ChannelCode` HAVING COUNT(*) > 1").limit(1).count():
    raise ValueError("Lookup cardinality or coverage failure")
if spark.sql("SELECT 1 FROM `mb_silver_lines_e3ed7864d457ff73` a LEFT ANTI JOIN `mb_silver_channel_3345ca77339c8a23` b ON a.`mb_batch` = b.`mb_batch` AND a.`ChannelCode` = b.`ChannelCode` WHERE a.`mb_batch` = 's001' AND a.`Status` = 'PAID'").limit(1).count():
    raise ValueError("Lookup cardinality or coverage failure")
df = spark.sql("SELECT CAST(a.`BusinessDate` AS date) AS `BusinessDate`, CAST(a.`Currency` AS string) AS `Currency`, CAST(a.`ChannelCode` AS string) AS `ChannelCode`, CAST(SUM(a.`NetAmount`) AS decimal(38,4)) AS `Total`, 's001' AS mb_batch FROM `mb_silver_lines_e3ed7864d457ff73` a INNER JOIN `mb_silver_channel_3345ca77339c8a23` b ON a.`mb_batch` = b.`mb_batch` AND a.`ChannelCode` = b.`ChannelCode` WHERE a.`mb_batch` = 's001' AND a.`Status` = 'PAID' GROUP BY CAST(a.`BusinessDate` AS date), CAST(a.`Currency` AS string), CAST(a.`ChannelCode` AS string)")
df.write.format("delta").mode("overwrite").saveAsTable("mb_gold_revenue_0af926ee4286a34a_candidate")

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

