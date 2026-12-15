section Section1;
[DataDestinations = {[Definition = [Kind = "Reference", QueryName = "mb_silver_channel_3345ca77339c8a23_candidate_DataDestination", IsNewTarget = true],
 Settings = [Kind = "Automatic", TypeSettings = [Kind = "Table"]]]}]
shared #"mb_silver_channel_3345ca77339c8a23_candidate" = let
    Raw = Lakehouse.Contents([HierarchicalNavigation = null, CreateNavigationProperties = false, EnableFolding = false]){[workspaceId = "{{workspace}}"]}[Data]{[lakehouseId = "{{lakehouse}}"]}[Data]{[Id = "mb_bronze_channel_e6d0d1aef420c568", ItemKind = "Table"]}[Data],
    Filtered = Table.SelectRows(Raw, each [mb_batch] = "s001"),
    Mapped = Table.FromRecords(List.Transform(Table.ToRecords(Filtered), (r) => [#"ChannelCode" = Text.Upper(Text.Trim(r[#"ChannelCode"], " "), "en-US"), #"Name" = r[#"Name"], mb_batch = r[mb_batch]]), {"ChannelCode", "Name", "mb_batch"}),
    Typed = Table.TransformColumnTypes(Mapped, {{"ChannelCode", type text}, {"Name", type text}, {"mb_batch", type text}})
in Typed;
shared #"mb_silver_channel_3345ca77339c8a23_candidate_DataDestination" = Lakehouse.Contents([HierarchicalNavigation = null, CreateNavigationProperties = false, EnableFolding = false]){[workspaceId = "{{workspace}}"]}[Data]{[lakehouseId = "{{lakehouse}}"]}[Data]{[Id = "mb_silver_channel_3345ca77339c8a23_candidate", ItemKind = "Table"]}?[Data]?;
