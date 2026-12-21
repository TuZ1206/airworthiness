import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Map;
import org.neo4j.configuration.GraphDatabaseSettings;
import org.neo4j.configuration.connectors.BoltConnector;
import org.neo4j.configuration.connectors.ConnectorPortRegister;
import org.neo4j.configuration.connectors.ConnectorType;
import org.neo4j.configuration.connectors.HttpConnector;
import org.neo4j.configuration.connectors.HttpsConnector;
import org.neo4j.configuration.helpers.SocketAddress;
import org.neo4j.dbms.api.DatabaseManagementService;
import org.neo4j.dbms.api.DatabaseManagementServiceBuilder;
import org.neo4j.kernel.internal.GraphDatabaseAPI;

/** A fresh, local-only Community instance. No existing home or credentials accepted. */
public final class LabNeo4j {
    private static DatabaseManagementService start(Path home, boolean bolt) {
        return new DatabaseManagementServiceBuilder(home)
            .setConfig(GraphDatabaseSettings.auth_enabled, true)
            .setConfig(GraphDatabaseSettings.udc_enabled, false)
            .setConfig(GraphDatabaseSettings.log_queries_parameter_logging_enabled, false)
            .setConfig(GraphDatabaseSettings.pagecache_memory, 64L * 1024 * 1024)
            .setConfig(GraphDatabaseSettings.routing_enabled, false)
            .setConfig(HttpConnector.enabled, false)
            .setConfig(HttpsConnector.enabled, false)
            .setConfig(BoltConnector.server_bolt_telemetry_enabled, false)
            .setConfig(BoltConnector.enabled, bolt)
            .setConfig(BoltConnector.listen_address, new SocketAddress("127.0.0.1", 0))
            .build();
    }

    public static void main(String[] args) throws Exception {
        var input = new BufferedReader(new InputStreamReader(System.in));
        var home = Files.createDirectory(Path.of("graph-home"));
        var setup = start(home, false);
        try {
            var password = input.readLine();
            if (password == null || password.length() < 32) throw new IllegalStateException("missing session secret");
            setup.database("system").executeTransactionally(
                "ALTER USER neo4j SET PASSWORD $secret CHANGE NOT REQUIRED", Map.of("secret", password));
        } finally {
            setup.shutdown();
        }
        var trial = start(home, true);
        try {
            var api = (GraphDatabaseAPI) trial.database("neo4j");
            var registry = api.getDependencyResolver().resolveDependency(ConnectorPortRegister.class);
            var address = registry.getLocalAddress(ConnectorType.BOLT);
            if (!"127.0.0.1".equals(address.getHost())) throw new IllegalStateException("unexpected bind");
            System.out.println("READY " + address.getPort());
            System.out.flush();
            input.readLine();
        } finally {
            trial.shutdown();
        }
    }
}
