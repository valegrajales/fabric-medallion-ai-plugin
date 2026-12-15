CREATE TABLE dbo.OrderLines(LineId int, ChannelCode varchar(10), NetAmount decimal(19,2), Currency varchar(3), Status varchar(10), BusinessDate date);
CREATE TABLE dbo.Channel(ChannelCode varchar(10), Name varchar(50));
